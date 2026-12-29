from __future__ import annotations

import unittest
from dataclasses import replace

from fpl.model import Projection, best_xi, optimise

from factories import make_bootstrap, make_player_pool


def make_projections(players):
    return [
        Projection(player, "T1 (H)", 3.0, float((player.id * 7) % 11))
        for player in players
    ]


class OptimiseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.teams, self.players = make_player_pool()
        self.bootstrap = make_bootstrap(self.teams, self.players)
        self.projections = make_projections(self.players)

    def test_squad_respects_all_fpl_rules(self) -> None:
        choice = optimise(self.bootstrap, self.projections)
        self.assertEqual(len(choice.squad), 15)
        self.assertEqual(len(choice.starting_xi), 11)
        self.assertEqual(len(choice.bench), 4)
        self.assertLessEqual(choice.cost, 1000)

        counts = {"GKP": 0, "DEF": 0, "MID": 0, "FWD": 0}
        for player in choice.squad:
            counts[player.position] += 1
        self.assertEqual(counts, {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3})

        team_counts: dict[int, int] = {}
        for player in choice.squad:
            team_counts[player.team_id] = team_counts.get(player.team_id, 0) + 1
        self.assertLessEqual(max(team_counts.values()), 3)

        xi_counts = {"GKP": 0, "DEF": 0, "MID": 0, "FWD": 0}
        for player in choice.starting_xi:
            xi_counts[player.position] += 1
        self.assertEqual(xi_counts["GKP"], 1)
        self.assertTrue(3 <= xi_counts["DEF"] <= 5)
        self.assertTrue(2 <= xi_counts["MID"] <= 5)
        self.assertTrue(1 <= xi_counts["FWD"] <= 3)

        self.assertIn(choice.captain, choice.starting_xi)
        self.assertIn(choice.vice_captain, choice.starting_xi)
        self.assertNotEqual(choice.captain, choice.vice_captain)

    def test_expected_points_matches_starting_xi_plus_captain(self) -> None:
        choice = optimise(self.bootstrap, self.projections)
        by_id = {p.player.id: p.expected_points for p in self.projections}
        expected = sum(by_id[p.id] for p in choice.starting_xi) + by_id[choice.captain.id]
        self.assertAlmostEqual(choice.expected_points, expected)
        self.assertAlmostEqual(choice.squad_points, sum(by_id[p.id] for p in choice.squad))

    def test_lock_and_ban(self) -> None:
        low = min(self.projections, key=lambda p: p.expected_points)
        high = max(self.projections, key=lambda p: p.expected_points)
        choice = optimise(
            self.bootstrap,
            self.projections,
            locked={low.player.id},
            banned={high.player.id},
        )
        squad_ids = {p.id for p in choice.squad}
        self.assertIn(low.player.id, squad_ids)
        self.assertNotIn(high.player.id, squad_ids)

    def test_budget_is_enforced(self) -> None:
        expensive = [
            Projection(
                player,
                "-",
                0.0,
                float(player.id),
            )
            for player in self.players
        ]
        choice = optimise(self.bootstrap, expensive, budget=600)
        self.assertLessEqual(choice.cost, 600)

    def test_unavailable_players_excluded_by_default(self) -> None:
        self.players[0] = replace(self.players[0], status="i")
        bootstrap = make_bootstrap(self.teams, self.players)
        projections = make_projections(self.players)
        choice = optimise(bootstrap, projections)
        self.assertNotIn(self.players[0].id, {p.id for p in choice.squad})

    def test_risk_favours_high_ceiling_players(self) -> None:
        target = self.players[0]
        projections = [
            Projection(
                player,
                "T1 (H)",
                3.0,
                1.0 if player.id == target.id else 3.0,
                ceiling=20.0 if player.id == target.id else 3.0,
            )
            for player in self.players
        ]
        neutral = optimise(self.bootstrap, projections, risk=0.0)
        risky = optimise(self.bootstrap, projections, risk=0.5)

        self.assertNotIn(target.id, {p.id for p in neutral.squad})
        self.assertIn(target.id, {p.id for p in risky.squad})
        # The punt can be selected, but the armband stays on the best expected starter.
        self.assertNotEqual(risky.captain.id, target.id)
        self.assertIn(risky.captain, risky.starting_xi)
        self.assertAlmostEqual(risky.risk, 0.5)
        # Ten starters on 3.0 plus the punt on 1.0, then the captain's 3.0 doubled.
        self.assertAlmostEqual(risky.expected_points, 10 * 3.0 + 1.0 + 3.0)
        # The punt's ceiling uplift counts once in the XI (0.5 * 19).
        self.assertAlmostEqual(
            risky.objective_points, risky.expected_points + 0.5 * (20.0 - 1.0)
        )

    def test_infeasible_locked_player_raises(self) -> None:
        unavailable = replace(self.players[0], chance_of_playing=0)
        players = [unavailable, *self.players[1:]]
        bootstrap = make_bootstrap(self.teams, players)
        with self.assertRaises(ValueError):
            optimise(
                bootstrap,
                make_projections(players),
                locked={unavailable.id},
            )


class BestXITests(unittest.TestCase):
    def test_best_xi_respects_rules_and_doubles_captain(self) -> None:
        teams, players = make_player_pool()
        bootstrap = make_bootstrap(teams, players)
        points = {player.id: float((player.id * 13) % 17) for player in players}

        result = best_xi(players, points, rules=bootstrap.rules)
        self.assertEqual(len(result.players), 11)
        self.assertIsNotNone(result.captain)

        counts = {"GKP": 0, "DEF": 0, "MID": 0, "FWD": 0}
        team_counts: dict[int, int] = {}
        for player in result.players:
            counts[player.position] += 1
            team_counts[player.team_id] = team_counts.get(player.team_id, 0) + 1
        self.assertEqual(counts["GKP"], 1)
        self.assertTrue(3 <= counts["DEF"] <= 5)
        self.assertTrue(2 <= counts["MID"] <= 5)
        self.assertTrue(1 <= counts["FWD"] <= 3)
        self.assertLessEqual(max(team_counts.values()), 3)

        self.assertIn(result.captain, result.players)
        expected = sum(points[p.id] for p in result.players) + points[result.captain.id]
        self.assertAlmostEqual(result.total_points, expected)
        self.assertEqual(
            result.total_points,
            max(
                sum(points[p.id] for p in result.players) + points[p.id]
                for p in result.players
            ),
        )

    def test_best_xi_no_budget_constraint(self) -> None:
        teams, players = make_player_pool()
        bootstrap = make_bootstrap(teams, players)
        points = {player.id: 1.0 for player in players}
        points[players[0].id] = 50.0  # expensive or not, must be picked
        result = best_xi(players, points, rules=bootstrap.rules)
        self.assertIn(players[0].id, {p.id for p in result.players})
        self.assertEqual(result.captain.id, players[0].id)


if __name__ == "__main__":
    unittest.main()
