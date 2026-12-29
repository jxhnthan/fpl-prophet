"""Thin cached client for the public Fantasy Premier League JSON API."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

from .models import Bootstrap, Fixture, Gameweek, Player, Rules, Team

BASE_URL = "https://fantasy.premierleague.com/api"
USER_AGENT = "Mozilla/5.0 (compatible; fpl-optimiser/0.1)"
DEFAULT_CACHE_DIR = Path(os.environ.get("FPL_CACHE_DIR", Path.home() / ".cache" / "fpl"))
DEFAULT_TTL_SECONDS = 300
DEFAULT_RETRIES = 2
DEFAULT_BACKOFF_SECONDS = 0.5
MAX_RETRY_DELAY_SECONDS = 8.0
TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}


class FPLClient:
    """Fetches FPL API JSON with an on-disk cache keyed by URL."""

    def __init__(
        self,
        cache_dir: Path | str | None = None,
        ttl: int = DEFAULT_TTL_SECONDS,
        timeout: float = 20.0,
        retries: int = DEFAULT_RETRIES,
        backoff: float = DEFAULT_BACKOFF_SECONDS,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
        self.ttl = ttl
        self.timeout = timeout
        self.retries = max(0, int(retries))
        self.backoff = max(0.0, float(backoff))
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
        self.memory: dict[str, tuple[float, Any]] = {}
        self._lock = threading.RLock()
        self._parsed_bootstrap: tuple[dict[str, Any], Bootstrap] | None = None
        self._parsed_fixtures: tuple[list[dict[str, Any]], list[Fixture]] | None = None
        self._last_fetched_epoch: float | None = None

    @property
    def last_fetched_at(self) -> str | None:
        """UTC timestamp of the most recent FPL response used (network or disk cache)."""
        if self._last_fetched_epoch is None:
            return None
        return datetime.fromtimestamp(
            self._last_fetched_epoch, tz=timezone.utc
        ).isoformat(timespec="seconds")

    def _record_fetched(self, epoch: float) -> None:
        if self._last_fetched_epoch is None or epoch > self._last_fetched_epoch:
            self._last_fetched_epoch = epoch

    def get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        refresh: bool = False,
        ttl: int | None = None,
    ) -> Any:
        url = f"{BASE_URL}/{path.strip('/')}/"
        if params:
            url = f"{url}?{urlencode(params)}"
        max_age = self.ttl if ttl is None else ttl
        now = time.time()

        with self._lock:
            if not refresh and url in self.memory:
                fetched_at, data = self.memory[url]
                if now - fetched_at <= max_age:
                    return data

            cache_path = self._cache_path(url)
            cached = self._read_cache(cache_path)
            if not refresh and cached is not None:
                mtime, data = cached
                if now - mtime <= max_age:
                    self._record_fetched(mtime)
                    self.memory[url] = (now, data)
                    return data

            try:
                data = self._fetch(url)
            except requests.RequestException:
                if cached is None:
                    raise
                # Fall back to the last good response when FPL is unreachable.
                mtime, data = cached
                self._record_fetched(mtime)
                self.memory[url] = (now, data)
                return data

            self._write_cache(cache_path, data)
            self._record_fetched(now)
            self.memory[url] = (now, data)
            return data

    def _fetch(self, url: str) -> Any:
        attempts = self.retries + 1
        timeout = self.timeout
        if isinstance(timeout, (int, float)):
            timeout = (min(10.0, float(timeout)), float(timeout))
        for attempt in range(attempts):
            try:
                response = self._session.get(url, timeout=timeout)
                response.raise_for_status()
                return response.json()
            except requests.RequestException as exc:
                transient = isinstance(exc, (requests.ConnectionError, requests.Timeout))
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status in TRANSIENT_STATUS_CODES:
                    transient = True
                if not transient or attempt >= attempts - 1:
                    raise
                delay = min(self.backoff * (2**attempt), MAX_RETRY_DELAY_SECONDS)
                retry_after = getattr(getattr(exc, "response", None), "headers", {}).get(
                    "Retry-After"
                )
                if retry_after:
                    try:
                        delay = min(float(retry_after), MAX_RETRY_DELAY_SECONDS)
                    except ValueError:
                        pass
                if delay > 0:
                    time.sleep(delay)
        raise RuntimeError("unreachable")  # pragma: no cover

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode()).hexdigest()[:24]
        return self.cache_dir / f"{digest}.json"

    @staticmethod
    def _read_cache(cache_path: Path) -> tuple[float, Any] | None:
        try:
            mtime = cache_path.stat().st_mtime
            data = json.loads(cache_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            # Corrupted or unreadable cache entry: discard it and refetch.
            try:
                cache_path.unlink()
            except OSError:
                pass
            return None
        return mtime, data

    @staticmethod
    def _write_cache(cache_path: Path, data: Any) -> None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = cache_path.with_name(
            f".{cache_path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        try:
            with tmp_path.open("w", encoding="utf-8") as handle:
                json.dump(data, handle)
            os.replace(tmp_path, cache_path)
        finally:
            try:
                tmp_path.unlink()
            except OSError:
                pass

    def bootstrap_raw(self, *, refresh: bool = False) -> dict[str, Any]:
        return self.get("bootstrap-static", refresh=refresh)

    def bootstrap(self, *, refresh: bool = False) -> Bootstrap:
        with self._lock:
            raw = self.bootstrap_raw(refresh=refresh)
            if self._parsed_bootstrap is not None and self._parsed_bootstrap[0] is raw:
                return self._parsed_bootstrap[1]
            parsed = Bootstrap(
                teams={t["id"]: Team.from_api(t) for t in raw["teams"]},
                players=tuple(Player.from_api(p) for p in raw["elements"]),
                gameweeks=tuple(Gameweek.from_api(g) for g in raw["events"]),
                rules=Rules.from_api(raw["game_settings"], raw["element_types"]),
            )
            self._parsed_bootstrap = (raw, parsed)
            return parsed

    def fixtures(self, event: int | None = None, *, refresh: bool = False) -> list[Fixture]:
        params = {"event": event} if event is not None else None
        with self._lock:
            raw = self.get("fixtures", params, refresh=refresh)
            if (
                event is None
                and self._parsed_fixtures is not None
                and self._parsed_fixtures[0] is raw
            ):
                return self._parsed_fixtures[1]
            parsed = [Fixture.from_api(f) for f in raw]
            if event is None:
                self._parsed_fixtures = (raw, parsed)
            return parsed

    def event_live(
        self, event: int, *, refresh: bool = False, ttl: int | None = None
    ) -> dict[str, Any]:
        return self.get(f"event/{event}/live", refresh=refresh, ttl=ttl)

    def event_live_stats(
        self, event: int, *, refresh: bool = False, ttl: int | None = None
    ) -> dict[int, dict[str, Any]]:
        raw = self.event_live(event, refresh=refresh, ttl=ttl)
        return {int(element["id"]): element["stats"] for element in raw.get("elements", [])}
