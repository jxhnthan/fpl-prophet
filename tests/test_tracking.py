from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path

from fpl.server import DashboardState
from fpl.tracking import SnapshotStore, percentage_change, take_snapshot, track

from factories import make_bootstrap, make_fixture, make_player_pool


class FakeClient:
    def __init__(self, bootstrap, fixtures, live):
        self._bootstrap = bootstrap
        self._fixtures = fixtures
        self._live = live
        self.bootstrap_calls: list[bool] = []
        self.event_live_calls: list[tuple[int, bool, int | None]] = []

    def bootstrap(self, *, refresh: bool = False):
        self.bootstrap_calls.append(refresh)
        return self._bootstrap

    def fixtures(self, *, refresh: bool = False):
        return self._fixtures

    def event_live_stats(self, event: int, *, refresh: bool = False, ttl: int | None = None):
        self.event_live_calls.append((event, refresh, ttl))
        return self._live.get(event, {})


class TrackingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "fpl.sqlite"
        self.teams, self.players = make_player_pool(num_teams=6)
        self.bootstrap = make_bootstrap(self.teams, self.players)
        self.fixtures = [
            make_fixture(1, 1, 1, 2, finished=True, team_h_score=1, team_a_score=1),
            make_fixture(2, 1, 3, 4, finished=True, team_h_score=0, team_a_score=2),
            make_fixture(3, 2, 1, 3),
            make_fixture(4, 2, 2, 4),
        ]
        self.live = {
            1: {
                player.id: {"total_points": 2, "minutes": 90, "starts": 1}
                for player in self.players
            }
        }
        self.client = FakeClient(self.bootstrap, self.fixtures, self.live)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_store_roundtrip(self) -> None:
        with SnapshotStore(self.db) as store:
            self.assertIsNone(store.get(1))
            store.save(1, {"gameweek": 1, "formation": "4-4-2"})
            store.save(2, {"gameweek": 2, "formation": "3-5-2"})
            self.assertEqual(store.get(1)["formation"], "4-4-2")
            self.assertEqual([s["gameweek"] for s in store.all()], [1, 2])
            # saving the same gameweek replaces the previous payload
            store.save(1, {"gameweek": 1, "formation": "3-4-3"})
            self.assertEqual(store.get(1)["formation"], "3-4-3")
            self.assertEqual(len(store.all()), 2)

    def test_take_snapshot_records_legal_squad_and_projection_pool(self) -> None:
        with SnapshotStore(self.db) as store:
            payload = take_snapshot(store, self.client, gameweek=2)
            stored = store.get(2)
        self.assertEqual(payload["gameweek"], 2)
        self.assertEqual(len(payload["starting"]), 11)
        self.assertEqual(len(payload["bench"]), 4)
        self.assertEqual(len(payload["pool"]), len(self.players))
        self.assertTrue(
            all(
                isinstance(p["team_code"], int) and p["team_code"] > 0
                for p in [*payload["starting"], *payload["bench"]]
            )
        )
        self.assertEqual(payload["captain_id"], next(
            p["id"] for p in payload["starting"] if p["role"] == "captain"
        ))
        self.assertEqual(stored["formation"], payload["formation"])

    def test_track_evaluates_finished_and_pending_gameweeks(self) -> None:
        with SnapshotStore(self.db) as store:
            take_snapshot(store, self.client, gameweek=1)
            take_snapshot(store, self.client, gameweek=2)
            evaluations = track(store, self.client)
        by_gw = {ev.gameweek: ev for ev in evaluations}
        gw1, gw2 = by_gw[1], by_gw[2]
        self.assertTrue(gw1.finished)
        self.assertTrue(gw1.live)
        # eleven players on 2 pts, captain doubled (+2)
        self.assertEqual(gw1.actual_points, 11 * 2 + 2)
        self.assertEqual(gw1.average_score, 50)
        self.assertEqual(gw1.delta_average, 24 - 50)
        self.assertEqual(gw1.benchmark.best_xi_points, 11 * 2 + 2)
        self.assertEqual(gw1.diagnostics["players"], len(self.players))
        self.assertFalse(gw2.finished)
        self.assertFalse(gw2.live)
        self.assertIsNone(gw2.benchmark)

    def test_dashboard_summary_auto_snapshots_next_gameweek(self) -> None:
        with SnapshotStore(self.db) as store:
            state = DashboardState(store, self.client)
            self.assertIsNone(store.get(2))
            summary = state.summary()
            self.assertIsNotNone(store.get(2))
        self.assertEqual(summary["next_gameweek"], 2)
        self.assertEqual([gw["gameweek"] for gw in summary["gameweeks"]], [2])
        self.assertEqual(summary["totals"]["tracked"], 1)
        self.assertEqual(summary["totals"]["finished"], 0)

    def test_auto_update_idle_poll_interval(self) -> None:
        with SnapshotStore(self.db) as store:
            state = DashboardState(store, self.client)
            result = state.auto_update()
        self.assertEqual(result["poll_seconds"], 21600.0)
        self.assertEqual(result["next_gameweek"], 2)

    def test_auto_update_uses_configured_idle_interval(self) -> None:
        with SnapshotStore(self.db) as store:
            state = DashboardState(store, self.client, refresh_interval=1800.0)
            result = state.auto_update()
        self.assertEqual(result["poll_seconds"], 1800.0)

    def test_auto_update_live_poll_interval(self) -> None:
        from dataclasses import replace

        live_gw = replace(self.bootstrap.gameweeks[1], is_current=True, is_next=False)
        bootstrap = replace(
            self.bootstrap, gameweeks=(self.bootstrap.gameweeks[0], live_gw)
        )
        client = FakeClient(bootstrap, self.fixtures, self.live)
        with SnapshotStore(self.db) as store:
            state = DashboardState(store, client)
            result = state.auto_update()
        self.assertEqual(result["poll_seconds"], 300.0)
        self.assertEqual(result["next_gameweek"], 2)

    def test_dashboard_skips_snapshot_after_deadline(self) -> None:
        from dataclasses import replace

        past_gw = replace(
            self.bootstrap.gameweeks[1], deadline_time="2026-08-21T17:30:00Z"
        )
        bootstrap = replace(
            self.bootstrap, gameweeks=(self.bootstrap.gameweeks[0], past_gw)
        )
        client = FakeClient(bootstrap, self.fixtures, self.live)
        with SnapshotStore(self.db) as store:
            state = DashboardState(store, client)
            summary = state.summary()
            self.assertIsNone(store.get(2))
        self.assertEqual(summary["gameweeks"], [])

    def test_dashboard_reuses_evaluated_context_until_refresh(self) -> None:
        with SnapshotStore(self.db) as store:
            take_snapshot(store, self.client, gameweek=1)
            take_snapshot(store, self.client, gameweek=2)
            state = DashboardState(store, self.client)
            self.client.event_live_calls.clear()

            state.summary()
            first_calls = len(self.client.event_live_calls)
            self.assertGreater(first_calls, 0)

            state.summary()
            state.gameweek(1)
            self.assertEqual(len(self.client.event_live_calls), first_calls)

            state.summary(refresh=True)
            self.assertGreater(len(self.client.event_live_calls), first_calls)

    def test_dashboard_cache_invalidates_when_snapshot_is_saved(self) -> None:
        with SnapshotStore(self.db) as store:
            take_snapshot(store, self.client, gameweek=1)
            state = DashboardState(store, self.client)
            self.assertEqual(len(state.summary()["gameweeks"]), 2)
            updated = store.get(2)
            updated["expected_points"] = 99.0
            store.save(2, updated)
            row = next(r for r in state.summary()["gameweeks"] if r["gameweek"] == 2)
            self.assertEqual(row["predicted_points"], 99.0)

    def test_cached_summary_is_served_while_refresh_is_in_flight(self) -> None:
        entered = threading.Event()
        release = threading.Event()

        class BlockingClient(FakeClient):
            def bootstrap(self, *, refresh: bool = False):
                if refresh:
                    entered.set()
                    release.wait(timeout=5)
                return super().bootstrap(refresh=refresh)

        client = BlockingClient(self.bootstrap, self.fixtures, self.live)
        with SnapshotStore(self.db) as store:
            take_snapshot(store, client, gameweek=1)
            state = DashboardState(store, client)
            state.summary()

            refresher = threading.Thread(target=lambda: state.summary(refresh=True))
            refresher.start()
            try:
                self.assertTrue(entered.wait(timeout=2))
                started = time.monotonic()
                state.summary()
                self.assertLess(time.monotonic() - started, 0.5)
            finally:
                release.set()
                refresher.join(timeout=5)
            self.assertFalse(refresher.is_alive())

    def test_set_risk_keeps_previous_value_when_snapshot_fails(self) -> None:
        class FailingClient(FakeClient):
            def __init__(self, *args):
                super().__init__(*args)
                self.fail = False

            def fixtures(self, *, refresh: bool = False):
                if self.fail:
                    raise RuntimeError("FPL unavailable")
                return super().fixtures(refresh=refresh)

        client = FailingClient(self.bootstrap, self.fixtures, self.live)
        with SnapshotStore(self.db) as store:
            state = DashboardState(store, client, risk=0.5)
            client.fail = True
            with self.assertRaises(RuntimeError):
                state.set_risk(0.9)
            self.assertEqual(state.risk, 0.5)
            self.assertIsNone(store.get(2))

    def test_set_risk_updates_after_snapshot_succeeds(self) -> None:
        with SnapshotStore(self.db) as store:
            state = DashboardState(store, self.client, risk=0.5)
            payload = state.set_risk(0.9)
            self.assertEqual(state.risk, 0.9)
            self.assertEqual(payload["risk"], 0.9)
            self.assertEqual(store.get(2)["risk"], 0.9)

    def test_percentage_change(self) -> None:
        self.assertEqual(percentage_change(68, 60), 13.3)
        self.assertEqual(percentage_change(68, 80), -15.0)
        self.assertIsNone(percentage_change(68, 0))
        self.assertIsNone(percentage_change(68, None))


if __name__ == "__main__":
    unittest.main()
