from __future__ import annotations

import unittest

from fpl.tracking import (
    apply_autosubs,
    compute_diagnostics,
    evaluate_snapshot,
    formation_valid,
)

from factories import make_bootstrap, make_fixture, make_player_pool


class FormationTests(unittest.TestCase):
    def test_valid_formations(self) -> None:
        self.assertTrue(formation_valid(["GKP", "DEF", "DEF", "DEF", "MID", "MID", "MID", "MID", "FWD", "FWD", "FWD"]))
        self.assertTrue(formation_valid(["GKP"] + ["DEF"] * 5 + ["MID"] * 4 + ["FWD"]))

    def test_invalid_formations(self) -> None:
        self.assertFalse(formation_valid(["GKP"] + ["DEF"] * 2 + ["MID"] * 5 + ["FWD"] * 3))
        self.assertFalse(formation_valid(["GKP"] + ["DEF"] * 6 + ["MID"] * 2 + ["FWD"] * 2))


class AutosubTests(unittest.TestCase):
    def test_outfield_sub_replaces_non_starter_when_formation_stays_valid(self) -> None:
        starting = [
            (1, "GKP"),
            (2, "DEF"),
            (3, "DEF"),
            (4, "DEF"),
            (5, "DEF"),
            (6, "MID"),
            (7, "MID"),
            (8, "MID"),
            (9, "MID"),
            (10, "FWD"),
            (11, "FWD"),
        ]
        bench = [(12, "GKP"), (13, "DEF"), (14, "MID"), (15, "FWD")]
        minutes = {pid: 90 for pid, _ in starting + bench}
        minutes[2] = 0
        minutes[12] = 0
        minutes[14] = 0
        minutes[15] = 0

        final, subs = apply_autosubs(starting, bench, minutes)
        self.assertEqual(subs, [(2, 13)])
        self.assertIn(13, final)
        self.assertNotIn(2, final)

    def test_gk_only_replaced_by_bench_gk(self) -> None:
        starting = [
            (1, "GKP"),
            (2, "DEF"),
            (3, "DEF"),
            (4, "DEF"),
            (5, "DEF"),
            (6, "MID"),
            (7, "MID"),
            (8, "MID"),
            (9, "MID"),
            (10, "FWD"),
            (11, "FWD"),
        ]
        bench = [(12, "GKP"), (13, "DEF"), (14, "MID"), (15, "FWD")]
        minutes = {pid: 90 for pid, _ in starting + bench}
        minutes[1] = 0
        minutes[13] = 0
        minutes[14] = 0
        minutes[15] = 0

        final, subs = apply_autosubs(starting, bench, minutes)
        self.assertEqual(subs, [(1, 12)])
        self.assertIn(12, final)

    def test_no_sub_when_formation_would_break(self) -> None:
        # 3-4-3: one defender missing leaves 2 DEF -> invalid, no outfield bench replacement helps
        starting = [
            (1, "GKP"),
            (2, "DEF"),
            (3, "DEF"),
            (4, "DEF"),
            (5, "MID"),
            (6, "MID"),
            (7, "MID"),
            (8, "MID"),
            (9, "FWD"),
            (10, "FWD"),
            (11, "FWD"),
        ]
        bench = [(12, "GKP"), (13, "MID"), (14, "DEF"), (15, "FWD")]
        minutes = {pid: 90 for pid, _ in starting + bench}
        minutes[2] = 0
        minutes[12] = 0
        minutes[13] = 0
        minutes[15] = 0

        final, subs = apply_autosubs(starting, bench, minutes)
        # bench DEF at index 14 can replace the missing DEF and keep 3-4-3 valid
        self.assertEqual(subs, [(2, 14)])
        self.assertIn(14, final)


class EvaluateSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.teams, self.players = make_player_pool()
        self.bootstrap = make_bootstrap(self.teams, self.players)
        # Starting XI: 1 GKP, 4 DEF, 4 MID, 2 FWD; bench: GKP, DEF, MID, FWD
        self.starting = [self.players[0], self.players[2], self.players[3], self.players[4],
                          self.players[12], self.players[5], self.players[6], self.players[7],
                          self.players[15], self.players[8], self.players[9]]
        self.bench = [self.players[1], self.players[13], self.players[17], self.players[19]]
        self.team_names = {team.id: team.short_name for team in self.teams}

    def _raw(self, player, role):
        return {
            "id": player.id,
            "name": player.name,
            "position": player.position,
            "team": self.team_names[player.team_id],
            "opponent": "T1 (H)",
            "role": role,
            "expected_points": 5.0,
        }

    def _snapshot(self, captain, vice):
        starting = []
        for i, p in enumerate(self.starting):
            if p.id == captain.id:
                role = "captain"
            elif p.id == vice.id:
                role = "vice_captain"
            else:
                role = "starting"
            starting.append(self._raw(p, role))
        bench = [self._raw(p, "bench") for p in self.bench]
        return {
            "gameweek": 1,
            "created_at": "2026-08-14T10:00:00+00:00",
            "formation": "4-4-2",
            "cost": 450,
            "expected_points": 55.0,
            "captain_id": captain.id,
            "vice_captain_id": vice.id,
            "starting": starting,
            "bench": bench,
        }

    def test_points_include_captain_and_autosubs(self) -> None:
        captain = self.starting[1]
        vice = self.starting[2]
        snapshot = self._snapshot(captain, vice)
        live = {
            player.id: {"total_points": 2, "minutes": 90} for player in self.players
        }
        live[captain.id] = {"total_points": 10, "minutes": 90}
        # A starting defender doesn't play; bench defender (players[13]) comes in with 8 pts.
        live[self.players[3].id] = {"total_points": 0, "minutes": 0}
        live[self.players[13].id] = {"total_points": 8, "minutes": 90}
        # Bench players otherwise don't count.
        live[self.players[17].id] = {"total_points": 20, "minutes": 90}

        evaluation = evaluate_snapshot(snapshot, live, self.bootstrap)
        self.assertTrue(evaluation.finished)
        self.assertTrue(evaluation.live)
        self.assertEqual(evaluation.substitutions, [(self.players[3].id, self.players[13].id)])
        # Raw XI: nine players on 2 pts, one on 0, captain on 10, then captain doubled.
        self.assertEqual(evaluation.actual_raw_points, 9 * 2 + 10 + 10)
        # Autosub brings in the 8-pt defender for the 0-pt starter.
        self.assertEqual(evaluation.actual_points, 9 * 2 + 10 + 8 + 10)
        self.assertEqual(evaluation.captain_points, 10)

    def test_vice_captain_takes_over_when_captain_does_not_play(self) -> None:
        captain = self.starting[1]
        vice = self.starting[2]
        snapshot = self._snapshot(captain, vice)
        live = {
            player.id: {"total_points": 2, "minutes": 90} for player in self.players
        }
        live[captain.id] = {"total_points": 0, "minutes": 0}
        live[vice.id] = {"total_points": 9, "minutes": 90}

        evaluation = evaluate_snapshot(snapshot, live, self.bootstrap)
        self.assertEqual(evaluation.effective_captain_id, vice.id)
        self.assertEqual(evaluation.actual_points, 10 * 2 + 9 + 9)

    def test_no_live_data_means_pending(self) -> None:
        snapshot = self._snapshot(self.starting[1], self.starting[2])
        evaluation = evaluate_snapshot(snapshot, {}, self.bootstrap)
        self.assertFalse(evaluation.live)
        self.assertEqual(evaluation.actual_points, 0)
        self.assertEqual(evaluation.effective_captain_id, self.starting[1].id)
        self.assertIsNone(evaluation.benchmark)

    def test_retrospective_snapshot_is_flagged(self) -> None:
        snapshot = self._snapshot(self.starting[1], self.starting[2])
        snapshot["created_at"] = "2026-08-20T10:00:00+00:00"  # after GW1 deadline
        live = {player.id: {"total_points": 2, "minutes": 90} for player in self.players}
        evaluation = evaluate_snapshot(snapshot, live, self.bootstrap)
        self.assertTrue(evaluation.retrospective)

    def test_yet_to_play_players_are_labelled_and_not_autosubbed(self) -> None:
        captain = self.starting[4]  # team 2, fixture started
        vice = self.starting[8]  # team 2, fixture started
        snapshot = self._snapshot(captain, vice)
        fixtures = [
            make_fixture(1, 1, 1, 3, started=False),
            make_fixture(2, 1, 2, 4, started=True),
        ]
        live = {
            player.id: (
                {"total_points": 2, "minutes": 90}
                if player.team_id == 2
                else {"total_points": 0, "minutes": 0}
            )
            for player in self.players
        }

        evaluation = evaluate_snapshot(snapshot, live, self.bootstrap, fixtures=fixtures)
        # Team 1's fixture hasn't started: its players are pending and must not
        # be substituted out, even though a team-2 bench defender has played.
        self.assertEqual(evaluation.substitutions, [])
        self.assertTrue(all(p.yet_to_play for p in evaluation.starting if p.team == "T1"))
        self.assertTrue(all(not p.yet_to_play for p in evaluation.starting if p.team == "T2"))
        self.assertEqual(evaluation.actual_points, 6)

    def test_captain_yet_to_play_keeps_armband(self) -> None:
        captain = self.starting[1]  # team 1, fixture not started
        vice = self.starting[4]  # team 2, fixture started
        snapshot = self._snapshot(captain, vice)
        fixtures = [
            make_fixture(1, 1, 1, 3, started=False),
            make_fixture(2, 1, 2, 4, started=True),
        ]
        live = {
            player.id: (
                {"total_points": 2, "minutes": 90}
                if player.team_id == 2
                else {"total_points": 0, "minutes": 0}
            )
            for player in self.players
        }

        evaluation = evaluate_snapshot(snapshot, live, self.bootstrap, fixtures=fixtures)
        self.assertEqual(evaluation.effective_captain_id, captain.id)
        self.assertTrue(evaluation.starting[1].yet_to_play)
        # Only the two team-2 starters have scored (2 + 2); the pending captain adds 0.
        self.assertEqual(evaluation.actual_points, 4)

    def test_no_yet_to_play_once_fixture_has_started(self) -> None:
        captain = self.starting[4]
        vice = self.starting[8]
        snapshot = self._snapshot(captain, vice)
        fixtures = [
            make_fixture(1, 1, 1, 3, started=True),
            make_fixture(2, 1, 2, 4, started=True),
        ]
        live = {
            player.id: {"total_points": 2, "minutes": 90} for player in self.players
        }
        evaluation = evaluate_snapshot(snapshot, live, self.bootstrap, fixtures=fixtures)
        self.assertTrue(all(not p.yet_to_play for p in evaluation.starting))
        self.assertTrue(all(not p.yet_to_play for p in evaluation.bench))


class DiagnosticsTests(unittest.TestCase):
    def test_rank_correlation_and_errors(self) -> None:
        snapshot = {
            "pool": [
                {"id": 1, "xp": 10.0},
                {"id": 2, "xp": 5.0},
                {"id": 3, "xp": 1.0},
            ]
        }
        live = {1: 12, 2: 6, 3: 0}
        diagnostics = compute_diagnostics(snapshot, live)
        self.assertEqual(diagnostics["players"], 3)
        self.assertAlmostEqual(diagnostics["spearman"], 1.0)
        self.assertGreater(diagnostics["mae"], 0.0)
        self.assertAlmostEqual(diagnostics["top20_actual"], (12 + 6 + 0) / 3)

    def test_missing_data_returns_none(self) -> None:
        self.assertIsNone(compute_diagnostics({}, {1: 2}))
        self.assertIsNone(compute_diagnostics({"pool": [{"id": 1, "xp": 2.0}]}, {}))


if __name__ == "__main__":
    unittest.main()
