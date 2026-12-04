"""Time and response-size budgets shared by external certification lookups."""
import asyncio
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx


class UpstreamError(RuntimeError):
    pass


class LookupDeadline:
    def __init__(self):
        self.end = time.monotonic() + 60

    def remaining(self):
        remaining = self.end - time.monotonic()
        if remaining <= 0:
            raise UpstreamError("Certification lookup exceeded its time limit.")
        return remaining

    def pause(self, seconds, sleep):
        if seconds >= self.remaining():
            raise UpstreamError("Certification lookup exceeded its time limit.")
        sleep(seconds)


def retry_wait(value, attempt):
    backoff = min(2 ** attempt, 10)
    if not value:
        return backoff
    try:
        seconds = float(value)
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            seconds = (retry_at - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return backoff
    if seconds > 10:
        # Respect a long provider cooldown without holding a scan or browser slot.
        raise UpstreamError("Provider requested a longer retry delay. Try again later.")
    return max(backoff, seconds) if math.isfinite(seconds) else backoff


class LookupSession:
    """Cancel the whole HTTP exchange even when a provider trickles response bytes."""
    def __init__(self):
        self.headers = {}
        self.cookies = httpx.Cookies()

    def get(self, url, *, timeout, allow_redirects=True):
        # Playwright's synchronous client runs an event loop on the scan thread.
        # In that context, run this cancellation-scoped request on its own loop.
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self._get(url, timeout, allow_redirects))
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, self._get(url, timeout, allow_redirects)).result()

    async def _get(self, url, timeout, redirects):
        async with asyncio.timeout(timeout):
            async with httpx.AsyncClient(headers=self.headers, cookies=self.cookies,
                                         timeout=timeout, follow_redirects=redirects) as client:
                async with client.stream("GET", url) as response:
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(data) + len(chunk) > 4_000_000:
                            raise UpstreamError("Provider response exceeded the lookup size limit.")
                        data.extend(chunk)
                    self.cookies = client.cookies
                    # aiter_bytes already decoded any content encoding.
                    headers = dict(response.headers)
                    headers.pop("content-encoding", None)
                    return httpx.Response(response.status_code, headers=headers, content=bytes(data))
