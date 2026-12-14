"""HTTP client that respects robots.txt, per-host rate limits and caches responses."""

import logging
import threading
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class RobotsDisallowed(RuntimeError):
    pass


class PoliteHttpClient:
    def __init__(
        self,
        user_agent: str | None = None,
        min_delay: float | None = None,
        timeout: float | None = None,
        transport: httpx.BaseTransport | None = None,
        cache_ttl: float = 900.0,
    ) -> None:
        self.user_agent = user_agent or settings.http_user_agent
        self.min_delay = settings.http_min_delay_seconds if min_delay is None else min_delay
        self.client = httpx.Client(
            headers={"User-Agent": self.user_agent, "Accept-Language": "fr,en;q=0.8"},
            timeout=timeout or settings.http_timeout_seconds,
            follow_redirects=True,
            transport=transport,
        )
        self._robots: dict[str, RobotFileParser | None] = {}
        self._last_hit: dict[str, float] = {}
        self._cache: dict[str, tuple[float, httpx.Response]] = {}
        self._lock = threading.Lock()
        self.cache_ttl = cache_ttl

    def _robots_for(self, url: str) -> RobotFileParser | None:
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        if base not in self._robots:
            parser: RobotFileParser | None = RobotFileParser()
            try:
                response = self.client.get(f"{base}/robots.txt")
                if response.status_code >= 400:
                    parser = None  # no robots.txt → no restriction
                else:
                    parser.parse(response.text.splitlines())
            except httpx.HTTPError:
                parser = None
            self._robots[base] = parser
        return self._robots[base]

    def allowed(self, url: str) -> bool:
        parser = self._robots_for(url)
        return True if parser is None else parser.can_fetch(self.user_agent, url)

    def _throttle(self, host: str) -> None:
        with self._lock:
            wait = self.min_delay - (time.monotonic() - self._last_hit.get(host, 0.0))
            if wait > 0:
                time.sleep(wait)
            self._last_hit[host] = time.monotonic()

    def get(
        self, url: str, *, params: dict | None = None, respect_robots: bool = True, headers: dict | None = None
    ) -> httpx.Response:
        full = str(httpx.URL(url, params=params)) if params else url
        cached = self._cache.get(full)
        if cached and time.monotonic() - cached[0] < self.cache_ttl:
            return cached[1]
        if respect_robots and not self.allowed(full):
            raise RobotsDisallowed(f"robots.txt disallows {full}")
        self._throttle(urlparse(full).netloc)
        response = self.client.get(full, headers=headers)
        if response.status_code == 429:
            raise httpx.HTTPStatusError("Rate limited", request=response.request, response=response)
        response.raise_for_status()
        self._cache[full] = (time.monotonic(), response)
        return response

    def close(self) -> None:
        self.client.close()
