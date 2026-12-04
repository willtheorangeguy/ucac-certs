"""Enforce byte limits before form parsing, including bodies without Content-Length."""
import re
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import PlainTextResponse

from .files import MAX_BYTES
from .worker import MAX_HTML_BYTES


def _origin(value):
    try:
        url = urlsplit(value)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
            return None
        return url.scheme, url.hostname, url.port if url.port is not None else (443 if url.scheme == "https" else 80)
    except ValueError:
        return None


class RequestLimits:
    def __init__(self, app, origin):
        self.origin = _origin(origin)
        if self.origin is None:
            raise ValueError("BASE_URL requires a valid origin and port.")
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def private_send(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["Content-Security-Policy"] = "frame-ancestors 'none'"
                headers["X-Frame-Options"] = "DENY"
            await send(message)

        if scope["method"] != "POST":
            return await self.app(scope, receive, private_send)

        path = scope["path"]
        headers = Headers(scope=scope)
        if not path.startswith("/worker/"):
            sources = headers.getlist("origin") or headers.getlist("referer")
            if len(sources) != 1 or _origin(sources[0]) != self.origin:
                return await PlainTextResponse("Same-origin request required.", status_code=403)(
                    scope, receive, private_send
                )
        limit = 64 * 1024
        if path in {"/login", "/verify"}:
            limit = 4096
        elif re.fullmatch(r"/staff/[0-9]+/files", path):
            limit = MAX_BYTES + 8192
        elif path.startswith("/worker/jobs/"):
            limit = MAX_HTML_BYTES + 2048

        rejected = PlainTextResponse("Request body too large.", status_code=413)
        declared = Headers(scope=scope).get("content-length")
        if declared and (not declared.isascii() or not declared.isdigit()
                         or len(declared) > 12 or int(declared) > limit):
            return await rejected(scope, receive, private_send)

        # Read only when the downstream route requests the body, so authenticated
        # endpoints can reject anonymous callers before allocating upload buffers.
        consumed = 0

        async def bounded_receive():
            nonlocal consumed
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > limit:
                    raise HTTPException(413, "Request body too large.")
            return message

        await self.app(scope, bounded_receive, private_send)
