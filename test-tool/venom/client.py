"""HTTP side: one shared session, an 8 s timeout like the grader's, and the guards that keep Venom on our own server."""
import asyncio
import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

BD = timezone(timedelta(hours=6))
OWN_HOSTS = {"cse-fest-preli-production.up.railway.app", "localhost", "127.0.0.1"}
LOCK, UNLOCK = datetime(2026, 12, 10, 22, 0, tzinfo=BD), datetime(2026, 12, 14, 22, 0, tzinfo=BD)
TIMEOUT = 8.0


class Refused(SystemExit):
    pass


def guard(url, now=None, override=False):
    """Refuse hosts that are not ours, and refuse our own live host while the real grader may be using it."""
    host, now = urlparse(url).hostname, now or datetime.now(BD)
    if host not in OWN_HOSTS:
        raise Refused(f"refused: {host!r} is not in OWN_HOSTS (venom/client.py). Only ever point Venom at our own server.")
    if host not in ("localhost", "127.0.0.1") and LOCK - timedelta(minutes=5) <= now < UNLOCK and not override:
        raise Refused("refused: submissions are locking or the grader's evaluation is on. Stressing the live server now can cost real marks.\n"
                      "Test against localhost, or pass --override-evaluation-lock if you really mean it.")


@dataclass
class Resp:
    status: int | None
    body: object
    raw: str
    ms: float
    err: str | None = None


def parse(status, raw, ms):
    try:
        return Resp(status, json.loads(raw), raw, ms)
    except ValueError:
        return Resp(status, None, raw, ms, "body is not JSON")


class HttpClient:
    def __init__(self, base, override=False):
        self.base, self.override, self.n = base.rstrip("/"), override, 0
        guard(self.base, override=override)

    async def __aenter__(self):
        import aiohttp
        self.aiohttp = aiohttp
        self.s = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0, ttl_dns_cache=600))
        return self

    async def __aexit__(self, *a):
        await self.s.close()

    async def request(self, method, path, data=None, headers=None, timeout=TIMEOUT):
        if self.n % 50 == 0:
            guard(self.base, override=self.override)   # a run that crosses the lock stops itself
        self.n += 1
        t = time.perf_counter()
        ms = lambda: (time.perf_counter() - t) * 1000
        try:
            async with self.s.request(method, self.base + path, data=data, allow_redirects=False,
                                      headers={"Content-Type": "application/json", **(headers or {})},
                                      timeout=self.aiohttp.ClientTimeout(total=timeout)) as r:
                raw = (await r.read()).decode("utf-8", "replace")
                return parse(r.status, raw, ms())
        except asyncio.TimeoutError:
            return Resp(None, None, "", ms(), f"TIMEOUT after {timeout:g}s")
        except (self.aiohttp.ClientError, OSError) as x:
            return Resp(None, None, "", ms(), f"{type(x).__name__}: {x}")

    async def decide(self, data: bytes, timeout=TIMEOUT):
        return await self.request("POST", "/decide", data, timeout=timeout)

    async def health(self):
        return await self.request("GET", "/health")
