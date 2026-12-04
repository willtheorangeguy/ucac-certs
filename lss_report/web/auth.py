from __future__ import annotations

import hmac
import secrets
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from itsdangerous import BadSignature, URLSafeTimedSerializer

from .db import Database
from .settings import LOGIN_CODE_MINUTES, SESSION_DAYS, Settings

SESSION_COOKIE = "lss_session"
PENDING_COOKIE = "lss_pending"
MAX_ATTEMPTS = 5
ATTEMPT_WINDOW_MINUTES = 15
CODE_LENGTH = 8
CODE_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Auth:
    def __init__(self, database: Database, settings: Settings) -> None:
        self.db = database
        self.settings = settings
        self._pending = URLSafeTimedSerializer(settings.session_secret, salt="lss-pending")

    def code_hash(self, email: str, code: str) -> str:
        """Bind the stored digest to its recipient and the server secret."""
        message = f"{email.strip().casefold()}:{code}".encode("utf-8")
        return hmac.new(self.settings.session_secret.encode("utf-8"), message, sha256).hexdigest()

    # --- rate limiting -------------------------------------------------
    def _rate_limited(self, identifier: str) -> bool:
        now = _now()
        cutoff = (now - timedelta(minutes=ATTEMPT_WINDOW_MINUTES)).isoformat()
        with self.db.write() as connection:
            connection.execute("BEGIN IMMEDIATE")
            hits = connection.execute(
                "SELECT COUNT(*) FROM login_attempt WHERE identifier=? AND created_at>?",
                (identifier, cutoff),
            ).fetchone()[0]
            if hits >= MAX_ATTEMPTS:
                return True
            connection.execute("INSERT INTO login_attempt(identifier,created_at) VALUES (?,?)",
                               (identifier, now.isoformat()))
        return False

    def _delivery_code(self, email: str, created_at: str) -> str:
        # A keyed derivation lets us resend the same code without
        # storing it in plaintext or invalidating an earlier delivery.
        message = f"delivery:{email}:{created_at}".encode()
        digest = hmac.digest(self.settings.session_secret.encode(), message, "sha256")
        value = int.from_bytes(digest, "big")
        characters = []
        for _ in range(CODE_LENGTH):
            value, index = divmod(value, len(CODE_ALPHABET))
            characters.append(CODE_ALPHABET[index])
        return "".join(characters)

    # --- one-time codes ------------------------------------------------
    def issue_login_code(self, email: str, *, client: str) -> str | None:
        """Return a sign-in code, or None when the request must be silently ignored.

        Callers must respond identically either way: whether an address is on the
        manager allowlist is not something an unauthenticated caller may learn.
        """
        email = email.strip().casefold()
        if len(email) > 254 or self._rate_limited(f"issue:{client}") or not self.settings.is_manager(email):
            return None

        with self.db.write() as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = _now()
            active = connection.execute(
                "SELECT created_at,last_sent_at,token_hash FROM login_token WHERE email=? AND used_at IS NULL "
                "AND expires_at>? AND last_sent_at IS NOT NULL",
                (email, now.isoformat()),
            ).fetchone()
            code = self._delivery_code(email, active["created_at"]) if active else None
            if active and hmac.compare_digest(active["token_hash"], self.code_hash(email, code)):
                if datetime.fromisoformat(active["last_sent_at"]) > now - timedelta(seconds=60):
                    return None
                connection.execute("UPDATE login_token SET last_sent_at=? WHERE email=?", (now.isoformat(), email))
                return code

            created = now.isoformat()
            code = self._delivery_code(email, created)
            connection.execute("DELETE FROM login_token WHERE email=?", (email,))
            connection.execute(
                "INSERT INTO login_token(token_hash,email,expires_at,created_at,last_sent_at) VALUES (?,?,?,?,?)",
                (self.code_hash(email, code), email, (now + timedelta(minutes=LOGIN_CODE_MINUTES)).isoformat(),
                 created, created),
            )
        return code

    def redeem(self, email: str, code: str, *, client: str) -> str | None:
        """Count guesses against their source. Other clients keep their own budget."""
        email = email.strip().casefold()
        code = code.strip().upper()
        if len(email) > 254 or self._rate_limited(f"guess:{client}") or len(code) != CODE_LENGTH:
            return None

        if not self.settings.is_manager(email):
            return None
        with self.db.write() as connection:
            now = _now().isoformat()
            cursor = connection.execute(
                "UPDATE login_token SET used_at=? WHERE email=? AND token_hash=? "
                "AND used_at IS NULL AND expires_at>?",
                (now, email, self.code_hash(email, code), now),
            )
            return email if cursor.rowcount == 1 else None

    # --- the address a code was sent to, carried between the two forms ---
    def create_pending(self, email: str) -> str:
        return self._pending.dumps(email.strip().casefold())

    def read_pending(self, cookie: str | None) -> str | None:
        if not cookie:
            return None
        try:
            return self._pending.loads(cookie, max_age=LOGIN_CODE_MINUTES * 60)
        except BadSignature:
            return None
        except Exception:
            return None

    # --- sessions ------------------------------------------------------
    def create_session(self, email: str) -> str:
        token = secrets.token_urlsafe(32)
        expires = _now() + timedelta(days=SESSION_DAYS)
        with self.db.write() as connection:
            connection.execute("INSERT INTO manager_session VALUES (?, ?, ?)",
                               (self._session_hash(token), email, expires.isoformat()))
        return token

    def _session_hash(self, token: str) -> str:
        return hmac.new(self.settings.session_secret.encode(), b"session:" + token.encode(), sha256).hexdigest()

    def read_session(self, cookie: str | None) -> str | None:
        if not cookie or len(cookie) != 43:
            return None
        row = self.db.query_one(
            "SELECT email FROM manager_session WHERE digest=? AND expires_at>?",
            (self._session_hash(cookie), _now().isoformat()),
        )
        return row["email"] if row and self.settings.is_manager(row["email"]) else None

    def logout(self, cookie: str | None) -> None:
        if cookie:
            with self.db.write() as connection:
                connection.execute("DELETE FROM manager_session WHERE digest=?", (self._session_hash(cookie),))

    def purge_expired(self) -> None:
        cutoff = (_now() - timedelta(days=1)).isoformat()
        with self.db.write() as connection:
            connection.execute("DELETE FROM login_token WHERE expires_at < ?", (cutoff,))
            connection.execute("DELETE FROM login_attempt WHERE created_at < ?", (cutoff,))
            connection.execute("DELETE FROM manager_session WHERE expires_at <= ?", (_now().isoformat(),))
