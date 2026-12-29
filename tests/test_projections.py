from __future__ import annotations

import unittest
from dataclasses import replace

from fpl.model import build_history, project

from factories import make_bootstrap, make_fixture, make_player_pool


def live_entry(minutes=90, starts=1, xg=0.0, xa=0.0, saves=0.0, defcon=0.0, bonus=0):
    return {
        "minutes": minutes,
        "starts": starts,
        "expected_goals": xg,
        "expected_assists": xa,
        "saves": saves,
        "defensive_contribution": defcon,
        "bonus": bonus,
        "total_points": 2,
    }


class BuildHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.teams, self.players = make_player_pool(num_teams=4)
        self.bootstrap = make_bootstrap(self.teams, self.players)

    def test_recent_form_is_recency_weighted_and_starts_from_zero_season_rates(self) -> None:
        live = {
            1: {p.id: live_entry(minutes=0, starts=0) for p in self.players},
            2: {p.id: live_entry(minutes=0, starts=0) for p in self.players},
        }
        star = self.players[0]
        # GW1: 1 xG in 90 mins; GW2: 0 xG in 90 mins (more recent, so weighted higher)
        live[1][star.id] = live_entry(xg=1.0)
        live[2][star.id] = live_entry(xg=0.0)

        history = build_history(self.bootstrap, [], live, target_event=3)
        rates = history.players[star.id]
        self.assertGreater(rates.xg90, 0.0)
        self.assertLess(rates.xg90, 1.0)
        self.assertGreater(rates.games_weight, 0.0)
        self.assertGreater(rates.start_rate, 0.0)

    def test_gameweeks_at_or_after_target_are_ignored(self) -> None:
        live = {1: {p.id: live_entry(xg=1.0) for p in self.players}}
        history = build_history(self.bootstrap, [], live, target_event=3)
        self.assertEqual(history.gameweeks, (1,))
        self.assertIsNone(build_history(self.bootstrap, [], live, target_event=1))

    def test_team_ratings_come_from_results_and_shrink_to_league_average(self) -> None:
        fixtures = [
            make_fixture(1, 1, 1, 2, finished=True, team_h_score=5, team_a_score=0),
            make_fixture(2, 2, 1, 3, finished=True, team_h_score=5, team_a_score=0),
            make_fixture(3, 2, 2, 4, finished=True, team_h_score=2, team_a_score=2),
        ]
        live = {gw: {p.id: live_entry() for p in self.players} for gw in (1, 2)}
        history = build_history(self.bootstrap, fixtures, live, target_event=3)

        # Team 1 scored 10 and conceded 0 in two home games.
        self.assertGreater(history.teams[1].attack_home, history.league_average)
        self.assertLess(history.teams[1].defence_home, history.league_average)
        # Team 2 conceded 5 in one away game.
        self.assertGreater(history.teams[2].defence_away, history.league_average)
        self.assertGreater(history.league_average, 0.0)


class ProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.teams, self.players = make_player_pool(num_teams=4)
        self.bootstrap = make_bootstrap(self.teams, self.players)

    def test_players_without_fixtures_project_zero(self) -> None:
        fixtures = [make_fixture(1, 2, 1, 2)]
        projections = {p.player.id: p for p in project(self.bootstrap, fixtures, 2)}
        team3_player = next(p for p in self.players if p.team_id == 3)
        self.assertEqual(projections[team3_player.id].expected_points, 0.0)
        self.assertEqual(projections[team3_player.id].opponent, "-")

    def test_players_unavailable_project_zero(self) -> None:
        players = [replace(self.players[0], chance_of_playing=0), *self.players[1:]]
        bootstrap = make_bootstrap(self.teams, players)
        fixtures = [make_fixture(1, 2, 1, 2)]
        projections = {p.player.id: p for p in project(bootstrap, fixtures, 2)}
        self.assertEqual(projections[players[0].id].expected_points, 0.0)

    def test_home_and_away_fixture_labels(self) -> None:
        fixtures = [make_fixture(1, 2, 1, 2), make_fixture(2, 2, 3, 4)]
        projections = {p.player.id: p for p in project(self.bootstrap, fixtures, 2)}
        self.assertEqual(projections[self.players[0].id].opponent, "T2 (H)")
        self.assertEqual(projections[self.players[10].id].opponent, "T1 (A)")

    def test_higher_xg_gets_higher_projection(self) -> None:
        players = [
            replace(self.players[0], expected_goals_per_90=0.8),
            self.players[1],
            replace(self.players[2], expected_goals_per_90=0.1),
            *self.players[3:],
        ]
        bootstrap = make_bootstrap(self.teams, players)
        fixtures = [
            make_fixture(1, 1, 1, 2, finished=True, team_h_score=1, team_a_score=1),
            make_fixture(2, 2, 1, 2),
        ]
        projections = {p.player.id: p for p in project(bootstrap, fixtures, 2)}
        self.assertGreater(
            projections[players[0].id].expected_points,
            projections[players[2].id].expected_points,
        )

    def test_leaky_opponent_raises_attack_projection(self) -> None:
        fixtures = [
            make_fixture(1, 1, 1, 3, finished=True, team_h_score=1, team_a_score=1),
            make_fixture(2, 1, 3, 2, finished=True, team_h_score=4, team_a_score=0),
            make_fixture(3, 1, 4, 2, finished=True, team_h_score=4, team_a_score=0),
            make_fixture(4, 2, 1, 2),  # team 1 hosts team 2, who conceded 8 away
        ]
        live = {1: {p.id: live_entry() for p in self.players}}
        history = build_history(self.bootstrap, fixtures, live, target_event=2)
        players = [
            replace(self.players[0], expected_goals_per_90=0.5),
            *self.players[1:],
        ]
        bootstrap = make_bootstrap(self.teams, players)

        with_history = {p.player.id: p for p in project(bootstrap, fixtures, 2, history=history)}
        without_history = {p.player.id: p for p in project(bootstrap, fixtures, 2)}
        self.assertGreater(
            with_history[players[0].id].expected_points,
            without_history[players[0].id].expected_points,
        )

    def test_recent_form_moves_projection_away_from_season_rate(self) -> None:
        player = replace(self.players[0], expected_goals_per_90=1.0, minutes=900, starts=10)
        players = [player, *self.players[1:]]
        bootstrap = make_bootstrap(self.teams, players)
        live = {gw: {p.id: live_entry(xg=0.0) for p in players} for gw in (1, 2, 3)}
        history = build_history(bootstrap, [], live, target_event=4)
        fixtures = [
            make_fixture(1, 1, 1, 2, finished=True, team_h_score=1, team_a_score=1),
            make_fixture(2, 4, 1, 2),
        ]
        projection = next(
            p
            for p in project(bootstrap, fixtures, 4, history=history)
            if p.player.id == player.id
        )
        baseline = next(
            p
            for p in project(bootstrap, fixtures, 4)
            if p.player.id == player.id
        )
        self.assertLess(projection.expected_points, baseline.expected_points)


if __name__ == "__main__":
    unittest.main()
