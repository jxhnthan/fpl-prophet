from __future__ import annotations

import gzip
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import requests

from fpl.api import BASE_URL, FPLClient
from fpl.server import WEB_DIR, DashboardState, make_handler
from fpl.tracking import SnapshotStore, take_snapshot

from factories import make_bootstrap, make_fixture, make_player_pool


class FakeResponse:
    def __init__(self, payload=None, status: int = 200):
        self._payload = payload
        self.status_code = status
        self.headers: dict[str, str] = {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error", response=self)

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[str] = []
        self.headers: dict[str, str] = {}

    def get(self, url, timeout=None):
        self.calls.append(url)
        result = self.responses.pop(0) if self.responses else FakeResponse({})
        if isinstance(result, Exception):
            raise result
        return result


class FPLClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cache_dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _client(self, responses, **kwargs) -> FPLClient:
        client = FPLClient(cache_dir=self.cache_dir, retries=0, backoff=0.0, **kwargs)
        client._session = FakeSession(responses)
        return client

    def test_cache_is_atomic_and_reused(self) -> None:
        client = self._client([FakeResponse({"hello": "world"})])
        self.assertEqual(client.get("test"), {"hello": "world"})
        self.assertEqual(len(client._session.calls), 1)
        leftovers = [p.name for p in self.cache_dir.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

        other = self._client([requests.ConnectionError("should not be called")])
        self.assertEqual(other.get("test"), {"hello": "world"})
        self.assertEqual(other._session.calls, [])

    def test_corrupted_cache_is_discarded_and_refetched(self) -> None:
        client = self._client([FakeResponse({"ok": True})])
        cache_path = client._cache_path(f"{BASE_URL}/test/")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text("{not json", encoding="utf-8")

        self.assertEqual(client.get("test"), {"ok": True})
        self.assertEqual(json.loads(cache_path.read_text(encoding="utf-8")), {"ok": True})

    def test_stale_cache_used_when_fpl_is_unreachable(self) -> None:
        client = self._client([FakeResponse({"ok": True})])
        client.get("test")
        client._session = FakeSession([requests.ConnectionError("down")])

        self.assertEqual(client.get("test", refresh=True), {"ok": True})

    def test_network_error_without_cache_is_raised(self) -> None:
        client = self._client([requests.ConnectionError("down")])
        with self.assertRaises(requests.ConnectionError):
            client.get("test")

    def test_transient_errors_are_retried(self) -> None:
        client = self._client(
            [
                requests.ConnectionError("blip"),
                FakeResponse(status=503),
                FakeResponse({"ok": True}),
            ]
        )
        client.retries = 2
        self.assertEqual(client.get("test"), {"ok": True})
        self.assertEqual(len(client._session.calls), 3)

    def test_non_transient_error_is_not_retried(self) -> None:
        client = self._client([FakeResponse(status=404), FakeResponse({"ok": True})])
        client.retries = 2
        with self.assertRaises(requests.HTTPError):
            client.get("test")
        self.assertEqual(len(client._session.calls), 1)

    def test_last_fetched_at_is_recorded_from_cache_or_network(self) -> None:
        client = self._client([FakeResponse({"ok": True})])
        self.assertIsNone(client.last_fetched_at)
        client.get("test")
        self.assertIsNotNone(client.last_fetched_at)

        other = self._client([requests.ConnectionError("should not be called")])
        other.get("test")
        self.assertIsNotNone(other.last_fetched_at)

    def test_bootstrap_parsing_is_cached_for_unchanged_payload(self) -> None:
        raw = {
            "teams": [{"id": 1, "code": 1, "name": "Team 1", "short_name": "T1"}],
            "elements": [
                {
                    "id": 1,
                    "code": 1,
                    "first_name": "Test",
                    "second_name": "Player",
                    "web_name": "P1",
                    "team": 1,
                    "element_type": 1,
                }
            ],
            "events": [{"id": 1, "name": "Gameweek 1"}],
            "game_settings": {},
            "element_types": [],
        }
        client = self._client([FakeResponse(raw)])
        first = client.bootstrap()
        second = client.bootstrap()
        self.assertIs(first, second)
        self.assertEqual(len(client._session.calls), 1)


class FakeFPLClient:
    def __init__(self, bootstrap, fixtures, live):
        self._bootstrap = bootstrap
        self._fixtures = fixtures
        self._live = live
        self.bootstrap_calls: list[bool] = []

    def bootstrap(self, *, refresh: bool = False):
        self.bootstrap_calls.append(refresh)
        return self._bootstrap

    def fixtures(self, *, refresh: bool = False):
        return self._fixtures

    def event_live_stats(self, event: int, *, refresh: bool = False, ttl: int | None = None):
        return self._live.get(event, {})


class HandlerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "fpl.sqlite"
        self.store = SnapshotStore(self.db)
        teams, players = make_player_pool(num_teams=6)
        self.bootstrap = make_bootstrap(teams, players)
        self.fixtures = [
            make_fixture(1, 1, 1, 2, finished=True, team_h_score=1, team_a_score=1),
            make_fixture(2, 2, 1, 3),
        ]
        self.live = {
            1: {
                player.id: {"total_points": 2, "minutes": 90, "starts": 1}
                for player in players
            }
        }
        self.client = FakeFPLClient(self.bootstrap, self.fixtures, self.live)
        self.state = DashboardState(self.store, self.client)
        take_snapshot(self.store, self.client, gameweek=1)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.state))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.store.close()
        self.tmp.cleanup()

    def _request(self, path: str, *, headers: dict[str, str] | None = None, data=None):
        request = urllib.request.Request(self.base + path, headers=headers or {}, data=data)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()
            exc.close()
            return exc.code, dict(exc.headers), body

    def _json(self, path: str, **kwargs):
        status, _, body = self._request(path, **kwargs)
        return status, json.loads(body)

    def test_health_summary_and_gameweek(self) -> None:
        status, payload = self._json("/api/health")
        self.assertEqual((status, payload), (200, {"ok": True}))

        status, summary = self._json("/api/summary")
        self.assertEqual(status, 200)
        self.assertEqual(summary["next_gameweek"], 2)
        self.assertIn("last_refreshed_at", summary)
        self.assertEqual([row["gameweek"] for row in summary["gameweeks"]], [1, 2])

        status, detail = self._json("/api/gameweek/1")
        self.assertEqual(status, 200)
        self.assertEqual(detail["gameweek"], 1)

        status, _ = self._json("/api/gameweek/99")
        self.assertEqual(status, 404)

    def test_accuracy_endpoint(self) -> None:
        status, payload = self._json("/api/accuracy")
        self.assertEqual(status, 200)
        self.assertEqual([g["gameweek"] for g in payload["gameweeks"]], [1])
        self.assertGreater(len(payload["samples"]), 0)

    def test_invalid_query_parameters_return_400(self) -> None:
        self.assertEqual(self._json("/api/gameweek/not-a-number")[0], 400)
        self.assertEqual(self._json("/api/players?top=abc")[0], 400)
        self.assertEqual(self._json("/api/players?top=0")[0], 400)
        self.assertEqual(self._json("/api/players?gw=abc")[0], 400)

        status, payload = self._json("/api/players?top=2")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["players"]), 2)

    def test_refresh_flag_controls_cache_refill(self) -> None:
        self.assertEqual(self._json("/api/summary")[0], 200)
        self.client.bootstrap_calls.clear()

        self.assertEqual(self._json("/api/summary?refresh=false")[0], 200)
        self.assertEqual(self.client.bootstrap_calls, [])

        self.assertEqual(self._json("/api/summary?refresh=1")[0], 200)
        self.assertEqual(self.client.bootstrap_calls, [True])

    def test_post_risk_validates_body_and_updates_state(self) -> None:
        status, _ = self._json("/api/risk", data=b"not json")
        self.assertEqual(status, 400)
        status, _ = self._json("/api/risk", data=b"[]")
        self.assertEqual(status, 400)

        status, payload = self._json("/api/risk", data=b'{"risk": 0.8}')
        self.assertEqual(status, 201)
        self.assertEqual(payload["risk"], 0.8)
        self.assertEqual(self.state.risk, 0.8)

    def test_static_assets_are_cached_and_gzipped(self) -> None:
        status, headers, body = self._request("/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-cache")

        asset = next((WEB_DIR / "assets").glob("*.js"))
        status, headers, body = self._request(
            f"/assets/{asset.name}", headers={"Accept-Encoding": "gzip"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Encoding"), "gzip")
        self.assertIn("immutable", headers.get("Cache-Control", ""))
        self.assertEqual(gzip.decompress(body), asset.read_bytes())


if __name__ == "__main__":
    unittest.main()
