"""Thin cached client for the public Fantasy Premier League JSON API."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

from .models import Bootstrap, Fixture, Gameweek, Player, Rules, Team

BASE_URL = "https://fantasy.premierleague.com/api"
USER_AGENT = "Mozilla/5.0 (compatible; fpl-optimiser/0.1)"
DEFAULT_CACHE_DIR = Path(os.environ.get("FPL_CACHE_DIR", Path.home() / ".cache" / "fpl"))
DEFAULT_TTL_SECONDS = 300


class FPLClient:
    """Fetches FPL API JSON with an on-disk cache keyed by URL."""

    def __init__(
        self,
        cache_dir: Path | str | None = None,
        ttl: int = DEFAULT_TTL_SECONDS,
        timeout: float = 20.0,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
        self.ttl = ttl
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
        self.memory: dict[str, tuple[float, Any]] = {}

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

        if not refresh and url in self.memory:
            fetched_at, data = self.memory[url]
            if now - fetched_at <= max_age:
                return data

        cache_path = self._cache_path(url)
        if not refresh and cache_path.exists():
            age = now - cache_path.stat().st_mtime
            if age <= max_age:
                data = json.loads(cache_path.read_text())
                self.memory[url] = (now, data)
                return data

        response = self._session.get(url, timeout=self.timeout)
        response.raise_for_status()
        data = response.json()

        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(data))
        self.memory[url] = (now, data)
        return data

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode()).hexdigest()[:24]
        return self.cache_dir / f"{digest}.json"

    def bootstrap_raw(self, *, refresh: bool = False) -> dict[str, Any]:
        return self.get("bootstrap-static", refresh=refresh)

    def bootstrap(self, *, refresh: bool = False) -> Bootstrap:
        raw = self.bootstrap_raw(refresh=refresh)
        return Bootstrap(
            teams={t["id"]: Team.from_api(t) for t in raw["teams"]},
            players=tuple(Player.from_api(p) for p in raw["elements"]),
            gameweeks=tuple(Gameweek.from_api(g) for g in raw["events"]),
            rules=Rules.from_api(raw["game_settings"], raw["element_types"]),
        )

    def fixtures(self, event: int | None = None, *, refresh: bool = False) -> list[Fixture]:
        params = {"event": event} if event is not None else None
        return [Fixture.from_api(f) for f in self.get("fixtures", params, refresh=refresh)]

    def event_live(
        self, event: int, *, refresh: bool = False, ttl: int | None = None
    ) -> dict[str, Any]:
        return self.get(f"event/{event}/live", refresh=refresh, ttl=ttl)

    def event_live_stats(
        self, event: int, *, refresh: bool = False, ttl: int | None = None
    ) -> dict[int, dict[str, Any]]:
        raw = self.event_live(event, refresh=refresh, ttl=ttl)
        return {int(element["id"]): element["stats"] for element in raw.get("elements", [])}
