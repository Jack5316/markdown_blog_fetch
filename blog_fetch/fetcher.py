"""Polite HTTP fetcher with per-domain throttle and retries."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlparse

import requests

log = logging.getLogger(__name__)

DEFAULT_UA = (
    "blog-fetch/0.1 (+https://github.com/; Python-requests) "
    "Mozilla/5.0 (compatible)"
)
MAX_BYTES = 100 * 1024 * 1024  # 100 MB cap
TIMEOUT = 30
MAX_RETRIES = 3


@dataclass
class Fetcher:
    delay: float = 1.0
    user_agent: str = DEFAULT_UA
    timeout: int = TIMEOUT
    session: requests.Session = field(default_factory=requests.Session)
    _last_hit: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.session.headers.update({"User-Agent": self.user_agent})

    def _throttle(self, netloc: str) -> None:
        now = time.monotonic()
        last = self._last_hit.get(netloc, 0.0)
        wait = self.delay - (now - last)
        if wait > 0:
            time.sleep(wait)
        self._last_hit[netloc] = time.monotonic()

    def get(self, url: str, *, allow_404: bool = False) -> Optional[requests.Response]:
        """GET a URL with retries. Returns Response or None on failure."""
        netloc = urlparse(url).netloc
        backoff = 1.0
        for attempt in range(1, MAX_RETRIES + 1):
            self._throttle(netloc)
            try:
                resp = self.session.get(
                    url, timeout=self.timeout, stream=True, allow_redirects=True
                )
            except requests.RequestException as e:
                log.warning("GET %s failed (attempt %d/%d): %s", url, attempt, MAX_RETRIES, e)
                time.sleep(backoff)
                backoff *= 2
                continue

            if resp.status_code == 404:
                if allow_404:
                    return None
                log.info("GET %s -> 404", url)
                return None
            if resp.status_code in (429,) or 500 <= resp.status_code < 600:
                log.warning("GET %s -> %d (attempt %d/%d)", url, resp.status_code, attempt, MAX_RETRIES)
                time.sleep(backoff)
                backoff *= 2
                continue
            if not resp.ok:
                log.info("GET %s -> %d", url, resp.status_code)
                return None

            content = bytearray()
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                content.extend(chunk)
                if len(content) > MAX_BYTES:
                    log.warning("GET %s exceeded %d bytes, truncating", url, MAX_BYTES)
                    break
            resp._content = bytes(content)  # type: ignore[attr-defined]
            return resp

        return None

    def get_text(self, url: str) -> Optional[str]:
        resp = self.get(url)
        if resp is None:
            return None
        try:
            return resp.text
        except Exception as e:  # pragma: no cover
            log.warning("Decoding %s failed: %s", url, e)
            return None
