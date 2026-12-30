"""Dashboard server: JSON API plus the built React frontend.

The server is self-maintaining: every request and a background refresher
thread make sure a snapshot exists for the upcoming gameweek, so the model's
team is recorded automatically each week and results are picked up as soon as
a gameweek finishes.
"""

from __future__ import annotations

import gzip
import json
import mimetypes
import threading
import time
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .api import FPLClient
from .model import DEFAULT_RISK, Projection, load_projections
from .models import Bootstrap
from .tracking import (
    GameweekEvaluation,
    SnapshotStore,
    build_accuracy_report,
    evaluate_all,
    optimise_snapshot,
    parse_time,
    percentage_change,
)

WEB_DIR = Path(__file__).parent / "web"
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
LIVE_REFRESH_INTERVAL = 300.0  # while the current gameweek is still being played
CHECK_REFRESH_INTERVAL = 600.0  # finished, but FPL has not data-checked it yet
DEFAULT_REFRESH_INTERVAL = 21600.0  # idle: six hours
CONTEXT_CACHE_TTL = 60.0  # reuse evaluated state across bursts of requests
STATIC_CACHE: dict[tuple[str, int, bool], tuple[bytes, bool]] = {}
STATIC_CACHE_LOCK = threading.Lock()


def log(message: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[fpl] {stamp} {message}", flush=True)


def _flag(query: dict[str, list[str]], name: str) -> bool:
    values = query.get(name)
    if not values:
        return False
    return values[0].strip().lower() not in ("0", "false", "no", "off")


class DashboardState:
    def __init__(
        self,
        store: SnapshotStore,
        client: FPLClient,
        *,
        risk: float = DEFAULT_RISK,
        cache_ttl: float = CONTEXT_CACHE_TTL,
        refresh_interval: float = DEFAULT_REFRESH_INTERVAL,
    ) -> None:
        self.store = store
        self.client = client
        self.risk = max(0.0, min(1.0, float(risk)))
        self.cache_ttl = float(cache_ttl)
        self.refresh_interval = float(refresh_interval)
        self._lock = threading.RLock()
        # Serialises refreshes, snapshot writes and cache fills without blocking
        # readers that can be served from the context cache.
        self._refresh_lock = threading.Lock()
        self._benchmark_cache: dict[int, Any] = {}
        self._context_cache: (
            tuple[float, int, Bootstrap, list[GameweekEvaluation]] | None
        ) = None
        self._projections_cache: dict[
            tuple[int | None, int], tuple[float, Bootstrap, int, list[Projection]]
        ] = {}
        self._accuracy_cache: tuple[float, int, dict[str, Any]] | None = None

    def _invalidate(self) -> None:
        with self._lock:
            self._context_cache = None
            self._projections_cache.clear()
            self._accuracy_cache = None

    def _snapshot_block_reason(
        self, bootstrap: Bootstrap, *, now: datetime | None = None
    ) -> str | None:
        """Why the upcoming gameweek's squad should not be (re)recorded right now."""
        in_progress = bootstrap.in_progress_gameweek
        if in_progress is not None:
            return f"GW{in_progress.id} is still in progress"
        next_gw = bootstrap.next_gameweek
        if next_gw.finished:
            return f"GW{next_gw.id} has already finished"
        deadline = parse_time(next_gw.deadline_time)
        current = now or datetime.now(timezone.utc)
        if deadline is not None and current > deadline:
            return f"GW{next_gw.id} deadline has passed"
        return None

    def _ensure_next_snapshot(
        self, bootstrap: Bootstrap, *, update: bool = False
    ) -> dict[str, Any] | None:
        """Record the optimised squad for the upcoming gameweek.

        The next gameweek's squad is only launched once the current gameweek
        is over, and never after the target deadline (which would contain
        hindsight). With ``update=True`` an existing pre-deadline snapshot is
        refreshed so it always matches the latest projected squad; unchanged
        squads are not rewritten.
        """
        if self._snapshot_block_reason(bootstrap) is not None:
            return None

        next_gw = bootstrap.next_gameweek
        existing = self.store.get(next_gw.id)
        if existing is not None and not update:
            stored_risk = float(existing.get("risk", 0.0))
            if abs(stored_risk - self.risk) < 1e-9:
                return None

        event, payload = optimise_snapshot(
            self.client, gameweek=next_gw.id, risk=self.risk
        )
        if existing is not None:
            stored = {key: value for key, value in existing.items() if key != "created_at"}
            if stored == payload:
                return None
        self.store.save(event, payload)
        log(
            f"saved snapshot GW{payload['gameweek']} · {payload['formation']} · "
            f"£{payload['cost'] / 10:.1f}m · risk {payload['risk']:.2f} · "
            f"{payload['expected_points']:.2f} pts projected"
        )
        self._invalidate()
        return payload

    def set_risk(self, risk: float) -> dict[str, Any]:
        """Change the risk appetite and re-optimise the upcoming gameweek."""
        try:
            value = float(risk)
        except (TypeError, ValueError) as exc:
            raise ValueError("risk must be a number between 0 and 1") from exc
        if not 0.0 <= value <= 1.0:
            raise ValueError("risk must be between 0 and 1")

        with self._refresh_lock:
            bootstrap = self.client.bootstrap()
            in_progress = bootstrap.in_progress_gameweek
            if in_progress is not None:
                raise ValueError(
                    f"GW{in_progress.id} is still in progress; the next gameweek's "
                    "squad is launched once it finishes"
                )
            next_gw = bootstrap.next_gameweek
            deadline = parse_time(next_gw.deadline_time)
            if deadline is not None and datetime.now(timezone.utc) > deadline:
                raise ValueError(
                    f"GW{next_gw.id} deadline has passed; risk is locked for this gameweek"
                )
            event, payload = optimise_snapshot(
                self.client, gameweek=next_gw.id, risk=value
            )
            self.store.save(event, payload)
            with self._lock:
                self.risk = value
                self._context_cache = None
                self._projections_cache.clear()
            log(
                f"saved snapshot GW{payload['gameweek']} · {payload['formation']} · "
                f"£{payload['cost'] / 10:.1f}m · risk {payload['risk']:.2f} · "
                f"{payload['expected_points']:.2f} pts projected"
            )
            return payload

    def _cached_context(self) -> tuple[Bootstrap, list[GameweekEvaluation]] | None:
        with self._lock:
            cached = self._context_cache
            if cached is None:
                return None
            cached_at, revision, bootstrap, evaluations = cached
            if revision != self.store.revision:
                return None
            if time.monotonic() - cached_at > self.cache_ttl:
                return None
            return bootstrap, evaluations

    def _context(self, *, refresh: bool = False) -> tuple[Bootstrap, list[GameweekEvaluation]]:
        if not refresh:
            cached = self._cached_context()
            if cached is not None:
                return cached

        with self._refresh_lock:
            if not refresh:
                cached = self._cached_context()
                if cached is not None:
                    return cached
            bootstrap = self.client.bootstrap(refresh=refresh)
            self._ensure_next_snapshot(bootstrap)
            evaluations = evaluate_all(
                self.store,
                self.client,
                bootstrap,
                benchmark_cache=self._benchmark_cache,
                refresh=refresh,
            )
            with self._lock:
                self._accuracy_cache = None
                self._context_cache = (
                    time.monotonic(),
                    self.store.revision,
                    bootstrap,
                    evaluations,
                )
            return bootstrap, evaluations

    def auto_update(
        self, idle_interval: float | None = None
    ) -> dict[str, Any]:
        """Fetch fresh FPL data, snapshot the upcoming gameweek if needed and
        report how long until the next check is worth doing."""
        if idle_interval is None:
            idle_interval = self.refresh_interval
        with self._refresh_lock:
            bootstrap = self.client.bootstrap(refresh=True)
            current = next(
                (gw for gw in bootstrap.gameweeks if gw.is_current), None
            )
            if current is not None and (not current.finished or not current.data_checked):
                try:
                    self.client.event_live_stats(current.id, refresh=True)
                except Exception as exc:  # noqa: BLE001
                    log(f"live refresh failed: {exc}")
            payload = self._ensure_next_snapshot(bootstrap, update=True)
            self._invalidate()
            if current is not None and not current.finished:
                poll_seconds = LIVE_REFRESH_INTERVAL
            elif current is not None and not current.data_checked:
                poll_seconds = CHECK_REFRESH_INTERVAL
            else:
                poll_seconds = idle_interval
            return {
                "next_gameweek": bootstrap.next_gameweek.id,
                "next_deadline": bootstrap.next_gameweek.deadline_time,
                "snapshot_created": payload is not None,
                "poll_seconds": poll_seconds,
                "last_refreshed_at": getattr(self.client, "last_fetched_at", None),
            }

    def summary(self, *, refresh: bool = False) -> dict[str, Any]:
        bootstrap, evaluations = self._context(refresh=refresh)
        next_gw = bootstrap.next_gameweek
        rows = [
            {
                "gameweek": ev.gameweek,
                "finished": ev.finished,
                "is_current": ev.is_current,
                "live": ev.live,
                "retrospective": ev.retrospective,
                "risk": ev.risk,
                "predicted_points": ev.predicted_points,
                "objective_points": ev.objective_points,
                "actual_points": ev.actual_points,
                "average_score": ev.average_score,
                "delta_average": ev.delta_average,
                "delta_predicted": round(ev.delta_predicted, 2),
                "best_xi_points": ev.benchmark.best_xi_points if ev.benchmark else None,
                "best_squad_points": ev.benchmark.best_squad_points if ev.benchmark else None,
                "delta_best": round(ev.delta_best, 2) if ev.delta_best is not None else None,
                "pct_average": ev.pct_average,
                "pct_predicted": ev.pct_predicted,
                "pct_best": ev.pct_best,
                "formation": ev.formation,
                "cost": ev.cost,
                "captain_name": ev.captain_name,
                "captain_points": ev.captain_points,
            }
            for ev in evaluations
        ]
        finished = [ev for ev in evaluations if ev.finished]
        predicted = sum(ev.predicted_points for ev in finished)
        actual = sum(ev.actual_points for ev in finished)
        average = sum(ev.average_score for ev in finished)
        best_xi = sum(ev.benchmark.best_xi_points for ev in finished if ev.benchmark)
        best_squad = sum(ev.benchmark.best_squad_points for ev in finished if ev.benchmark)
        with self._lock:
            risk = self.risk
        return {
            "next_gameweek": next_gw.id,
            "next_deadline": next_gw.deadline_time,
            "last_refreshed_at": getattr(self.client, "last_fetched_at", None),
            "risk": risk,
            "gameweeks": rows,
            "totals": {
                "tracked": len(rows),
                "finished": len(finished),
                "predicted": round(predicted, 2),
                "actual": actual,
                "average": average,
                "delta_average": actual - average,
                "delta_predicted": round(actual - predicted, 2),
                "delta_best": round(actual - best_xi, 2),
                "pct_predicted": percentage_change(actual, predicted),
                "pct_average": percentage_change(actual, average),
                "pct_best": percentage_change(actual, best_xi),
                "best_xi": best_xi,
                "best_squad": best_squad,
            },
        }

    def gameweek(self, gameweek: int, *, refresh: bool = False) -> dict[str, Any]:
        _, evaluations = self._context(refresh=refresh)
        for ev in evaluations:
            if ev.gameweek == gameweek:
                return ev.to_dict()
        raise KeyError(f"no snapshot for gameweek {gameweek}")

    def accuracy(self, *, refresh: bool = False) -> dict[str, Any]:
        if not refresh:
            with self._lock:
                cached = self._accuracy_cache
                if (
                    cached is not None
                    and cached[1] == self.store.revision
                    and time.monotonic() - cached[0] <= self.cache_ttl
                ):
                    return cached[2]
        bootstrap, evaluations = self._context(refresh=refresh)
        report = build_accuracy_report(self.store, bootstrap, evaluations)
        with self._lock:
            self._accuracy_cache = (time.monotonic(), self.store.revision, report)
        return report

    def _projections(
        self, *, event: int | None = None, refresh: bool = False
    ) -> tuple[Bootstrap, int, list[Projection]]:
        key = (event, 1)
        if not refresh:
            with self._lock:
                cached = self._projections_cache.get(key)
                if cached is not None and time.monotonic() - cached[0] <= self.cache_ttl:
                    return cached[1], cached[2], cached[3]
        with self._refresh_lock:
            if not refresh:
                with self._lock:
                    cached = self._projections_cache.get(key)
                    if cached is not None and time.monotonic() - cached[0] <= self.cache_ttl:
                        return cached[1], cached[2], cached[3]
            bootstrap, gw, projections = load_projections(
                self.client, gameweek=event, horizon=1, refresh=refresh
            )
            with self._lock:
                self._projections_cache[key] = (
                    time.monotonic(),
                    bootstrap,
                    gw,
                    projections,
                )
            return bootstrap, gw, projections

    def bootstrap_players(
        self, *, top: int = 100, event: int | None = None, refresh: bool = False
    ) -> dict[str, Any]:
        bootstrap, gw, projections = self._projections(event=event, refresh=refresh)
        return {
            "gameweek": gw,
            "players": [
                {
                    "id": p.player.id,
                    "name": p.player.name,
                    "position": p.player.position,
                    "team": bootstrap.team(p.player.team_id).short_name,
                    "team_code": bootstrap.team(p.player.team_id).code,
                    "cost": p.player.cost,
                    "selected_by": p.player.selected_by,
                    "expected_points": round(p.expected_points, 2),
                    "opponent": p.opponent,
                    "difficulty": p.difficulty,
                }
                for p in projections[:top]
            ],
        }


def make_handler(state: DashboardState):
    class Handler(BaseHTTPRequestHandler):
        server_version = "fpl-dashboard/0.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _accepts_gzip(self) -> bool:
            return "gzip" in self.headers.get("Accept-Encoding", "").lower()

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(payload).encode()
            use_gzip = self._accepts_gzip() and len(body) >= 1024
            if use_gzip:
                body = gzip.compress(body)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            if use_gzip:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, relative: str) -> None:
            candidate = (WEB_DIR / relative.lstrip("/")).resolve()
            if not candidate.is_relative_to(WEB_DIR.resolve()) or not candidate.is_file():
                self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            content_type = (
                CONTENT_TYPES.get(candidate.suffix)
                or mimetypes.guess_type(candidate.name)[0]
                or "application/octet-stream"
            )
            accepts_gzip = self._accepts_gzip()
            try:
                stat = candidate.stat()
                cache_key = (str(candidate), stat.st_mtime_ns, accepts_gzip)
                with STATIC_CACHE_LOCK:
                    cached = STATIC_CACHE.get(cache_key)
                if cached is None:
                    raw = candidate.read_bytes()
                    use_gzip = accepts_gzip and len(raw) >= 1024
                    cached = (gzip.compress(raw) if use_gzip else raw, use_gzip)
                    with STATIC_CACHE_LOCK:
                        STATIC_CACHE[cache_key] = cached
                body, use_gzip = cached
            except OSError:
                self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            if use_gzip:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            if candidate.is_relative_to((WEB_DIR / "assets").resolve()):
                self.send_header("Cache-Control", "public, max-age=31536000, immutable")
            else:
                self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query, keep_blank_values=True)
            refresh = _flag(query, "refresh")
            try:
                if path in ("/", "/index.html"):
                    self._send_file("index.html")
                elif path == "/api/health":
                    self._send_json({"ok": True})
                elif path == "/api/summary":
                    self._send_json(state.summary(refresh=refresh))
                elif path == "/api/accuracy":
                    self._send_json(state.accuracy(refresh=refresh))
                elif path == "/api/refresh":
                    self._send_json(state.auto_update())
                elif path.startswith("/api/gameweek/"):
                    raw_gw = path.rsplit("/", 1)[1]
                    if not raw_gw.isdigit():
                        self._send_json(
                            {"error": "gameweek must be a positive integer"},
                            HTTPStatus.BAD_REQUEST,
                        )
                        return
                    self._send_json(state.gameweek(int(raw_gw), refresh=refresh))
                elif path == "/api/players":
                    raw_top = query.get("top", ["100"])[0]
                    if not raw_top.isdigit() or int(raw_top) < 1:
                        self._send_json(
                            {"error": "top must be a positive integer"},
                            HTTPStatus.BAD_REQUEST,
                        )
                        return
                    top = min(int(raw_top), 1000)
                    gw = None
                    if "gw" in query:
                        raw_gw = query["gw"][0]
                        if not raw_gw.isdigit():
                            self._send_json(
                                {"error": "gw must be a positive integer"},
                                HTTPStatus.BAD_REQUEST,
                            )
                            return
                        gw = int(raw_gw)
                    self._send_json(
                        state.bootstrap_players(top=top, event=gw, refresh=refresh)
                    )
                elif path.startswith("/api/"):
                    self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                else:
                    self._send_file(path)
            except KeyError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.NOT_FOUND)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/api/risk":
                self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict) or "risk" not in body:
                    raise ValueError("request body must be a JSON object with a 'risk' field")
                payload = state.set_risk(body["risk"])
                self._send_json(payload, HTTPStatus.CREATED)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    return Handler


class AutoRefresher(threading.Thread):
    """Background thread that keeps the upcoming gameweek snapshot in place."""

    def __init__(self, state: DashboardState, interval: float = DEFAULT_REFRESH_INTERVAL) -> None:
        super().__init__(daemon=True, name="fpl-auto-refresher")
        self.state = state
        self.interval = interval
        self._stop_event = threading.Event()

    def run(self) -> None:
        while not self._stop_event.is_set():
            wait = self.interval
            try:
                result = self.state.auto_update(idle_interval=self.interval)
                wait = float(result.get("poll_seconds", self.interval))
            except Exception as exc:  # noqa: BLE001
                log(f"auto-refresh failed: {exc}")
                # Retry sooner than the idle interval so a transient FPL/API
                # failure doesn't leave the dashboard stale for hours.
                wait = min(self.interval, LIVE_REFRESH_INTERVAL)
            if self._stop_event.wait(wait):
                break

    def stop(self) -> None:
        self._stop_event.set()


def serve(
    state: DashboardState,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    auto_refresh: bool = True,
    refresh_interval: float = DEFAULT_REFRESH_INTERVAL,
) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(state))
    if auto_refresh:
        refresher = AutoRefresher(state, refresh_interval)
        refresher.start()
        server.refresher = refresher  # type: ignore[attr-defined]
    return server
