"""Small builders for synthetic FPL domain objects used in tests."""

from __future__ import annotations

from fpl.models import Bootstrap, Fixture, Gameweek, Player, Rules, Team


def make_team(team_id: int, name: str | None = None, strength: int = 3) -> Team:
    return Team(
        id=team_id,
        code=team_id,
        name=name or f"Team {team_id}",
        short_name=f"T{team_id}",
        strength_home=strength,
        strength_away=strength,
        attack_home=strength,
        attack_away=strength,
        defence_home=strength,
        defence_away=strength,
    )


def make_player(
    player_id: int,
    team_id: int,
    position: str,
    cost: int = 40,
    **overrides,
) -> Player:
    defaults = dict(
        id=player_id,
        code=player_id,
        first_name="Test",
        second_name=f"Player{player_id}",
        web_name=f"P{player_id}",
        team_id=team_id,
        position=position,
        cost=cost,
        status="a",
        chance_of_playing=100,
        news="",
        minutes=0,
        starts=0,
        goals_scored=0,
        assists=0,
        clean_sheets=0,
        saves=0,
        bonus=0,
        bps=0,
        yellow_cards=0,
        red_cards=0,
        own_goals=0,
        penalties_missed=0,
        penalties_saved=0,
        expected_goals_per_90=0.0,
        expected_assists_per_90=0.0,
        expected_goals_conceded_per_90=1.4,
        saves_per_90=0.0,
        defensive_contribution_per_90=0.0,
        penalty_taker=False,
        set_piece_taker=False,
        selected_by=5.0,
        ep_next=2.0,
    )
    defaults.update(overrides)
    return Player(**defaults)


def make_rules() -> Rules:
    return Rules(
        squad_size=15,
        squad_play=11,
        team_limit=3,
        budget=1000,
        squad_select={"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3},
        min_play={"GKP": 1, "DEF": 3, "MID": 2, "FWD": 1},
        max_play={"GKP": 1, "DEF": 5, "MID": 5, "FWD": 3},
    )


def make_player_pool(num_teams: int = 6) -> tuple[list[Team], list[Player]]:
    positions = ["GKP", "GKP", "DEF", "DEF", "DEF", "MID", "MID", "MID", "FWD", "FWD"]
    teams: list[Team] = []
    players: list[Player] = []
    next_id = 1
    for team_id in range(1, num_teams + 1):
        teams.append(make_team(team_id))
        for position in positions:
            players.append(
                make_player(
                    next_id,
                    team_id,
                    position,
                    cost=40,
                    minutes=900,
                    starts=10,
                )
            )
            next_id += 1
    return teams, players


def make_bootstrap(teams: list[Team], players: list[Player], rules: Rules | None = None) -> Bootstrap:
    gameweeks = (
        Gameweek(
            id=1,
            name="Gameweek 1",
            deadline_time="2026-08-14T17:30:00Z",
            finished=True,
            data_checked=True,
            is_current=False,
            is_next=False,
            is_previous=True,
            average_score=50,
        ),
        Gameweek(
            id=2,
            name="Gameweek 2",
            deadline_time="2099-08-21T17:30:00Z",
            finished=False,
            data_checked=False,
            is_current=False,
            is_next=True,
            is_previous=False,
            average_score=0,
        ),
    )
    return Bootstrap(
        teams={team.id: team for team in teams},
        players=tuple(players),
        gameweeks=gameweeks,
        rules=rules or make_rules(),
    )


def make_fixture(
    fixture_id: int,
    event: int,
    team_h: int,
    team_a: int,
    team_h_difficulty: int = 3,
    team_a_difficulty: int = 3,
    finished: bool = False,
    team_h_score: int | None = None,
    team_a_score: int | None = None,
    started: bool = False,
) -> Fixture:
    return Fixture(
        id=fixture_id,
        event=event,
        team_h=team_h,
        team_a=team_a,
        team_h_difficulty=team_h_difficulty,
        team_a_difficulty=team_a_difficulty,
        kickoff_time="2026-08-23T13:00:00Z",
        finished=finished,
        team_h_score=team_h_score,
        team_a_score=team_a_score,
        started=started,
    )
