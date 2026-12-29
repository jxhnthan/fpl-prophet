"""Expected-points projection model and MILP squad optimiser.

Projections blend season rates from the bootstrap payload with recency-weighted
form rebuilt from per-gameweek live history, and estimate team attack/defence
from finished match results. The optimiser then chooses the 15-man squad,
starting XI and captain subject to the official FPL constraints; the same
machinery computes the hindsight best XI benchmark.
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Collection

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .api import FPLClient
from .models import Bootstrap, Fixture, Player, Position, Team

GOAL_POINTS: dict[Position, int] = {"GKP": 10, "DEF": 6, "MID": 5, "FWD": 4}
ASSIST_POINTS = 3
CLEAN_SHEET_POINTS: dict[Position, int] = {"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0}
SAVES_PER_POINT = 3
DEFENSIVE_CONTRIBUTION_POINTS = 2
DEFENSIVE_CONTRIBUTION_THRESHOLD: dict[Position, int | None] = {
    "GKP": None,
    "DEF": 10,
    "MID": 12,
    "FWD": 12,
}

HORIZON_DECAY = 0.85
DEFAULT_TEAM_XGC = 1.4
MIN_ATTACK_MULT = 0.6
MAX_ATTACK_MULT = 1.6
MIN_EXPECTED_CONCEDED = 0.2
MAX_EXPECTED_CONCEDED = 4.0

HISTORY_HALF_LIFE = 4.0
PRIOR_GAMES = 3.0
TEAM_PRIOR_GAMES = 5.0
LEAGUE_GOALS_FALLBACK = 1.4
TEAM_XGC_BLEND = 0.5
DEFAULT_RISK = 0.5

BREAKDOWN_KEYS = (
    "appearance",
    "goals",
    "assists",
    "clean_sheet",
    "saves",
    "defensive_contribution",
    "bonus",
    "cards",
    "conceded",
)


@dataclass(frozen=True, slots=True)
class PlayerRates:
    xg90: float
    xa90: float
    saves90: float
    defcon90: float
    bonus90: float
    start_rate: float
    minutes_frac: float
    games_weight: float = 0.0
    minutes_weight: float = 0.0
    points_mean: float = 0.0
    points_std: float = 0.0
    points_p90: float = 0.0


@dataclass(frozen=True, slots=True)
class TeamRates:
    attack_home: float
    attack_away: float
    defence_home: float
    defence_away: float


@dataclass(frozen=True, slots=True)
class History:
    gameweeks: tuple[int, ...]
    players: dict[int, PlayerRates]
    teams: dict[int, TeamRates]
    league_average: float


@dataclass(frozen=True, slots=True)
class Projection:
    player: Player
    opponent: str
    difficulty: float
    expected_points: float
    breakdown: dict[str, float] = field(default_factory=dict)
    ceiling: float = 0.0


def project(
    bootstrap: Bootstrap,
    fixtures: Sequence[Fixture],
    event: int,
    horizon: int = 1,
    history: History | None = None,
) -> list[Projection]:
    """Project expected points per player over `horizon` gameweeks starting at `event`."""
    events = list(range(event, event + horizon))
    weights = {gw: HORIZON_DECAY**i for i, gw in enumerate(events)}
    total_weight = sum(weights.values())

    fixtures_by_team: dict[int, list[tuple[Fixture, bool]]] = defaultdict(list)
    team_games: dict[int, int] = defaultdict(int)
    for fixture in fixtures:
        if fixture.event in weights:
            fixtures_by_team[fixture.team_h].append((fixture, True))
            fixtures_by_team[fixture.team_a].append((fixture, False))
        if fixture.finished:
            team_games[fixture.team_h] += 1
            team_games[fixture.team_a] += 1

    team_xgc = _team_expected_conceded(bootstrap)
    league_attack, league_defence = _league_strengths(bootstrap)

    projections: list[Projection] = []
    for player in bootstrap.players:
        entries = fixtures_by_team.get(player.team_id, [])
        opponent_label = _opponent_label(bootstrap, entries)
        if not entries:
            projections.append(Projection(player, "-", 0.0, 0.0))
            continue

        games = team_games[player.team_id]
        if games == 0 or player.minutes == 0:
            expected = player.ep_next * player.chance_of_playing / 100
            difficulty = _average_difficulty(entries, weights)
            projections.append(
                Projection(
                    player, opponent_label, difficulty, expected, {"ep_next": expected}, expected
                )
            )
            continue

        rates = _blend_rates(
            _season_rates(player, games),
            history.players.get(player.id) if history else None,
        )
        p_start, p_sub, minutes_frac = _appearance_rates(player, rates)

        totals: dict[str, float] = defaultdict(float)
        difficulty_sum = 0.0
        for fixture, home in entries:
            weight = weights[fixture.event]
            opponent = bootstrap.team(fixture.team_a if home else fixture.team_h)
            breakdown = _fixture_breakdown(
                player,
                opponent,
                home=home,
                rates=rates,
                history=history,
                team_xgc=team_xgc[player.team_id],
                league_attack=league_attack,
                league_defence=league_defence,
                p_start=p_start,
                p_sub=p_sub,
                minutes_frac=minutes_frac,
            )
            for key, value in breakdown.items():
                totals[key] += weight * value
            difficulty_sum += weight * (
                fixture.team_h_difficulty if home else fixture.team_a_difficulty
            )

        expected = sum(totals.values()) / total_weight
        breakdown = {key: totals[key] / total_weight for key in BREAKDOWN_KEYS}
        ceiling = max(expected, rates.points_p90)
        projections.append(
            Projection(
                player,
                opponent_label,
                difficulty_sum / total_weight,
                expected,
                breakdown,
                ceiling,
            )
        )

    projections.sort(key=lambda proj: (-proj.expected_points, proj.player.web_name))
    return projections


def load_history(
    client: Any,
    bootstrap: Bootstrap,
    fixtures: Sequence[Fixture],
    *,
    target_event: int,
    refresh: bool = False,
    half_life: float = HISTORY_HALF_LIFE,
    finished_ttl: int = 86400,
) -> History | None:
    """Fetch per-gameweek live stats for finished gameweeks and build recent-form rates."""
    finished = [
        gw.id for gw in bootstrap.gameweeks if gw.finished and gw.id < target_event
    ]
    if not finished:
        return None
    live_by_gameweek = {
        gameweek: client.event_live_stats(
            gameweek, refresh=refresh, ttl=finished_ttl
        )
        for gameweek in finished
    }
    past_fixtures = [
        fixture for fixture in fixtures if fixture.event is None or fixture.event < target_event
    ]
    return build_history(
        bootstrap,
        past_fixtures,
        live_by_gameweek,
        target_event=target_event,
        half_life=half_life,
    )


def build_history(
    bootstrap: Bootstrap,
    fixtures: Sequence[Fixture],
    live_by_gameweek: Mapping[int, Mapping[int, Mapping[str, Any]]],
    *,
    target_event: int,
    half_life: float = HISTORY_HALF_LIFE,
) -> History | None:
    decay = 0.5 ** (1.0 / half_life)
    weights = {
        gw: decay ** (target_event - 1 - gw)
        for gw in live_by_gameweek
        if gw < target_event
    }
    if not weights:
        return None

    team_events: dict[int, set[int]] = defaultdict(set)
    for fixture in fixtures:
        if fixture.event in weights:
            team_events[fixture.team_h].add(fixture.event)
            team_events[fixture.team_a].add(fixture.event)
    all_weight = sum(weights.values())
    team_weights = {
        team_id: sum(weights[event] for event in events) or all_weight
        for team_id, events in team_events.items()
    }
    for team_id in bootstrap.teams:
        team_weights.setdefault(team_id, all_weight)

    accum: dict[int, list[float]] = defaultdict(lambda: [0.0] * 7)
    for gameweek, weight in weights.items():
        for player_id, stats in live_by_gameweek[gameweek].items():
            values = accum[player_id]
            minutes = _float(stats.get("minutes"))
            values[0] += weight * _float(stats.get("expected_goals"))
            values[1] += weight * _float(stats.get("expected_assists"))
            values[2] += weight * _float(stats.get("saves"))
            values[3] += weight * _float(stats.get("defensive_contribution"))
            values[4] += weight * _float(stats.get("bonus"))
            values[5] += weight * minutes
            values[6] += weight * (1.0 if stats.get("starts") else 0.0)

    players: dict[int, PlayerRates] = {}
    for player in bootstrap.players:
        team_weight = team_weights.get(player.team_id, all_weight)
        values = accum.get(player.id)
        if values is None or team_weight <= 0:
            players[player.id] = PlayerRates(0, 0, 0, 0, 0, 0, 0, team_weight, 0.0)
            continue
        minutes = values[5]
        if minutes > 0:
            scale = 90.0 / minutes
            rates = (
                values[0] * scale,
                values[1] * scale,
                values[2] * scale,
                values[3] * scale,
                values[4] * scale,
            )
        else:
            rates = (0.0, 0.0, 0.0, 0.0, 0.0)
        events = sorted(team_events.get(player.team_id, ()) or weights)
        points = [
            _float(live_by_gameweek[event].get(player.id, {}).get("total_points"))
            for event in events
        ]
        event_weights = [weights[event] for event in events]
        points_denominator = sum(event_weights) or 1.0
        points_mean = sum(
            w * pts for w, pts in zip(event_weights, points)
        ) / points_denominator
        points_var = sum(
            w * (pts - points_mean) ** 2 for w, pts in zip(event_weights, points)
        ) / points_denominator
        ordered = sorted(points)
        p90_index = min(max(len(ordered) - 1, 0), math.ceil(0.9 * len(ordered)) - 1)
        players[player.id] = PlayerRates(
            xg90=rates[0],
            xa90=rates[1],
            saves90=rates[2],
            defcon90=rates[3],
            bonus90=rates[4],
            start_rate=values[6] / team_weight,
            minutes_frac=minutes / (90.0 * team_weight),
            games_weight=team_weight,
            minutes_weight=minutes / 90.0,
            points_mean=points_mean,
            points_std=math.sqrt(points_var),
            points_p90=ordered[p90_index] if ordered else 0.0,
        )

    teams, league_average = _team_rates_from_results(bootstrap, fixtures)
    return History(
        gameweeks=tuple(sorted(weights)),
        players=players,
        teams=teams,
        league_average=league_average,
    )


def _season_rates(player: Player, team_games: int) -> PlayerRates:
    if team_games > 0:
        start_rate = min(1.0, player.starts / team_games)
        minutes_frac = min(1.0, player.minutes / (90.0 * team_games))
    else:
        start_rate = 0.0
        minutes_frac = 0.0
    has_sample = player.minutes >= 180
    bonus90 = player.bonus / (player.minutes / 90.0) if has_sample else 0.0
    return PlayerRates(
        xg90=player.expected_goals_per_90,
        xa90=player.expected_assists_per_90,
        saves90=player.saves_per_90,
        defcon90=player.defensive_contribution_per_90,
        bonus90=bonus90,
        start_rate=start_rate,
        minutes_frac=minutes_frac,
        games_weight=PRIOR_GAMES,
        minutes_weight=PRIOR_GAMES,
    )


def _blend_rates(season: PlayerRates, recent: PlayerRates | None) -> PlayerRates:
    if recent is None or recent.games_weight <= 0:
        return season

    games_weight = recent.games_weight + PRIOR_GAMES
    start_rate = (
        recent.games_weight * recent.start_rate + PRIOR_GAMES * season.start_rate
    ) / games_weight
    minutes_frac = (
        recent.games_weight * recent.minutes_frac + PRIOR_GAMES * season.minutes_frac
    ) / games_weight

    if recent.minutes_weight <= 0:
        xg90, xa90, saves90, defcon90, bonus90 = (
            season.xg90,
            season.xa90,
            season.saves90,
            season.defcon90,
            season.bonus90,
        )
    else:
        total = recent.minutes_weight + PRIOR_GAMES
        xg90 = (recent.minutes_weight * recent.xg90 + PRIOR_GAMES * season.xg90) / total
        xa90 = (recent.minutes_weight * recent.xa90 + PRIOR_GAMES * season.xa90) / total
        saves90 = (
            recent.minutes_weight * recent.saves90 + PRIOR_GAMES * season.saves90
        ) / total
        defcon90 = (
            recent.minutes_weight * recent.defcon90 + PRIOR_GAMES * season.defcon90
        ) / total
        bonus90 = (
            recent.minutes_weight * recent.bonus90 + PRIOR_GAMES * season.bonus90
        ) / total

    return PlayerRates(
        xg90=xg90,
        xa90=xa90,
        saves90=saves90,
        defcon90=defcon90,
        bonus90=bonus90,
        start_rate=start_rate,
        minutes_frac=minutes_frac,
        games_weight=games_weight,
        minutes_weight=recent.minutes_weight + PRIOR_GAMES,
        points_mean=recent.points_mean,
        points_std=recent.points_std,
        points_p90=recent.points_p90,
    )


def _team_rates_from_results(
    bootstrap: Bootstrap, fixtures: Sequence[Fixture]
) -> tuple[dict[int, TeamRates], float]:
    stats: dict[int, list[int]] = {team_id: [0] * 6 for team_id in bootstrap.teams}
    matches = 0
    total_goals = 0
    for fixture in fixtures:
        if (
            not fixture.finished
            or fixture.team_h_score is None
            or fixture.team_a_score is None
            or fixture.team_h not in stats
            or fixture.team_a not in stats
        ):
            continue
        home, away = stats[fixture.team_h], stats[fixture.team_a]
        home[0] += fixture.team_h_score
        home[1] += fixture.team_a_score
        home[2] += 1
        away[3] += fixture.team_a_score
        away[4] += fixture.team_h_score
        away[5] += 1
        total_goals += fixture.team_h_score + fixture.team_a_score
        matches += 1

    league_average = (
        total_goals / (2 * matches) if matches else LEAGUE_GOALS_FALLBACK
    )
    prior = TEAM_PRIOR_GAMES
    teams = {
        team_id: TeamRates(
            attack_home=(values[0] + prior * league_average) / (values[2] + prior),
            attack_away=(values[3] + prior * league_average) / (values[5] + prior),
            defence_home=(values[1] + prior * league_average) / (values[2] + prior),
            defence_away=(values[4] + prior * league_average) / (values[5] + prior),
        )
        for team_id, values in stats.items()
    }
    return teams, league_average


def _fixture_breakdown(
    player: Player,
    opponent: Team,
    *,
    home: bool,
    rates: PlayerRates,
    history: History | None,
    team_xgc: float,
    league_attack: float,
    league_defence: float,
    p_start: float,
    p_sub: float,
    minutes_frac: float,
) -> dict[str, float]:
    attack_mult, conceded = _team_factors(
        player,
        opponent,
        home=home,
        history=history,
        team_xgc=team_xgc,
        league_attack=league_attack,
        league_defence=league_defence,
    )
    clean_sheet_prob = math.exp(-conceded)

    xg = rates.xg90 * attack_mult
    xa = rates.xa90 * attack_mult

    threshold = DEFENSIVE_CONTRIBUTION_THRESHOLD[player.position]
    defensive = (
        DEFENSIVE_CONTRIBUTION_POINTS * _poisson_tail(rates.defcon90, threshold)
        if threshold
        else 0.0
    )

    season_minutes = max(player.minutes / 90, 1.0)
    has_sample = player.minutes >= 180
    penalty_saves = 5 * player.penalties_saved / season_minutes if has_sample else 0.0
    cards = (
        -(
            player.yellow_cards
            + 3 * player.red_cards
            + 2 * player.own_goals
            + 2 * player.penalties_missed
        )
        / season_minutes
        if has_sample
        else 0.0
    )

    return {
        "appearance": 2.0 * p_start + p_sub,
        "goals": xg * GOAL_POINTS[player.position] * minutes_frac,
        "assists": xa * ASSIST_POINTS * minutes_frac,
        "clean_sheet": clean_sheet_prob * CLEAN_SHEET_POINTS[player.position] * minutes_frac,
        "saves": (rates.saves90 / SAVES_PER_POINT + penalty_saves) * minutes_frac,
        "defensive_contribution": defensive * minutes_frac,
        "bonus": rates.bonus90 * minutes_frac,
        "cards": cards * minutes_frac,
        "conceded": _conceded_penalty(player.position, conceded) * minutes_frac,
    }


def _team_factors(
    player: Player,
    opponent: Team,
    *,
    home: bool,
    history: History | None,
    team_xgc: float,
    league_attack: float,
    league_defence: float,
) -> tuple[float, float]:
    """Return (attack multiplier, expected goals conceded) for one fixture."""
    opponent_attack = opponent.attack(home=not home)
    opponent_defence = opponent.defence(home=not home)
    attack_mult = _clamp(
        league_defence / max(opponent_defence, 1), MIN_ATTACK_MULT, MAX_ATTACK_MULT
    )
    conceded = team_xgc * (opponent_attack / league_attack)

    if history is None:
        return attack_mult, _clamp(conceded, MIN_EXPECTED_CONCEDED, MAX_EXPECTED_CONCEDED)

    own = history.teams.get(player.team_id)
    opp = history.teams.get(opponent.id)
    if own is None or opp is None:
        return attack_mult, _clamp(conceded, MIN_EXPECTED_CONCEDED, MAX_EXPECTED_CONCEDED)

    league = history.league_average
    opponent_conceded = opp.defence_away if home else opp.defence_home
    attack_mult = _clamp(opponent_conceded / league, MIN_ATTACK_MULT, MAX_ATTACK_MULT)

    own_conceded = own.defence_home if home else own.defence_away
    opponent_scored = opp.attack_away if home else opp.attack_home
    results_conceded = own_conceded * opponent_scored / league
    conceded = (
        TEAM_XGC_BLEND * results_conceded + (1 - TEAM_XGC_BLEND) * conceded
    )
    return attack_mult, _clamp(conceded, MIN_EXPECTED_CONCEDED, MAX_EXPECTED_CONCEDED)


def _appearance_rates(
    player: Player, rates: PlayerRates
) -> tuple[float, float, float]:
    """Return (P(start), P(sub appearance), expected minutes fraction)."""
    chance = player.chance_of_playing / 100
    p_start = chance * rates.start_rate
    minutes_frac = chance * rates.minutes_frac
    p_sub = max(0.0, min(1.0 - p_start, minutes_frac - p_start))
    return p_start, p_sub, minutes_frac


def _team_expected_conceded(bootstrap: Bootstrap) -> dict[int, float]:
    samples: dict[int, list[float]] = defaultdict(list)
    for player in bootstrap.players:
        if player.minutes >= 450 and player.expected_goals_conceded_per_90 > 0:
            samples[player.team_id].append(player.expected_goals_conceded_per_90)
    return {
        team_id: statistics.median(samples[team_id]) if samples[team_id] else DEFAULT_TEAM_XGC
        for team_id in bootstrap.teams
    }


def _league_strengths(bootstrap: Bootstrap) -> tuple[float, float]:
    teams = bootstrap.teams.values()
    attacks = [(team.attack(home=True) + team.attack(home=False)) / 2 for team in teams]
    defences = [(team.defence(home=True) + team.defence(home=False)) / 2 for team in teams]
    return (
        statistics.mean(attacks) if attacks else 3.0,
        statistics.mean(defences) if defences else 3.0,
    )


def _opponent_label(bootstrap: Bootstrap, entries: Sequence[tuple[Fixture, bool]]) -> str:
    labels = []
    for fixture, home in entries:
        opponent = bootstrap.team(fixture.team_a if home else fixture.team_h)
        labels.append(f"{opponent.short_name} ({'H' if home else 'A'})")
    return ", ".join(labels) if labels else "-"


def _average_difficulty(
    entries: Sequence[tuple[Fixture, bool]], weights: dict[int, float]
) -> float:
    if not entries:
        return 0.0
    total = sum(weights[fixture.event] for fixture, _ in entries)
    weighted = sum(
        weights[fixture.event] * (fixture.team_h_difficulty if home else fixture.team_a_difficulty)
        for fixture, home in entries
    )
    return weighted / total


def _poisson_tail(lam: float, threshold: int) -> float:
    """P(X >= threshold) for X ~ Poisson(lam)."""
    if lam <= 0:
        return 0.0
    cdf = 0.0
    term = math.exp(-lam)
    for k in range(threshold):
        if k > 0:
            term *= lam / k
        cdf += term
    return max(0.0, 1.0 - cdf)


def _conceded_penalty(position: Position, lam: float) -> float:
    """Expected -1 point per 2 goals conceded for GKP/DEF given Poisson(lam) goals."""
    if position not in ("GKP", "DEF") or lam <= 0:
        return 0.0
    expected = 0.0
    term = math.exp(-lam)
    for k in range(1, 20):
        term *= lam / k
        expected += (k // 2) * term
    return -expected


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


POSITION_ORDER: dict[Position, int] = {"GKP": 0, "DEF": 1, "MID": 2, "FWD": 3}
POSITIONS: tuple[Position, ...] = ("GKP", "DEF", "MID", "FWD")

Constraint = tuple[list[int], list[float], float, float]


@dataclass(frozen=True, slots=True)
class SquadChoice:
    squad: tuple[Player, ...]
    starting_xi: tuple[Player, ...]
    bench: tuple[Player, ...]
    captain: Player
    vice_captain: Player
    formation: str
    cost: int  # tenths of a million
    expected_points: float  # starting XI, captain doubled
    squad_points: float  # all 15 players, no captain bonus
    objective_points: float = 0.0  # expected points after the risk adjustment
    risk: float = 0.0  # 0 = expected points, 1 = pure ceiling


@dataclass(frozen=True, slots=True)
class BestXI:
    players: tuple[Player, ...]
    captain: Player | None
    total_points: float


def _solve_milp(
    objective: np.ndarray,
    constraints: Sequence[Constraint],
    n_vars: int,
    *,
    time_limit: float = 60.0,
) -> np.ndarray:
    row_index: list[int] = []
    col_index: list[int] = []
    data: list[float] = []
    lower: list[float] = []
    upper: list[float] = []
    for row, (cols, values, lb, ub) in enumerate(constraints):
        row_index.extend([row] * len(cols))
        col_index.extend(cols)
        data.extend(values)
        lower.append(lb)
        upper.append(ub)

    matrix = coo_matrix((data, (row_index, col_index)), shape=(len(constraints), n_vars)).tocsc()
    result = milp(
        c=objective,
        integrality=np.ones(n_vars),
        bounds=Bounds(np.zeros(n_vars), np.ones(n_vars)),
        constraints=LinearConstraint(matrix, np.array(lower), np.array(upper)),
        options={"time_limit": time_limit, "mip_rel_gap": 0.0},
    )
    if not result.success or result.x is None:
        raise RuntimeError(f"Optimiser failed: {result.message}")
    return result.x


def optimise(
    bootstrap: Bootstrap,
    projections: Sequence[Projection],
    *,
    budget: int | None = None,
    banned: Collection[int] = (),
    locked: Collection[int] = (),
    team_limit: int | None = None,
    available_only: bool = True,
    risk: float = DEFAULT_RISK,
    time_limit: float = 60.0,
) -> SquadChoice:
    """Pick the 15-man squad, starting XI and captain maximising expected points.

    With `risk` > 0 the objective uses
    `expected + risk * max(0, ceiling - expected)` per player, where `ceiling` is
    the player's 90th-percentile historical gameweek score, favouring players
    with more upside at a small expected-points cost.
    """
    rules = bootstrap.rules
    budget = rules.budget if budget is None else budget
    team_limit = rules.team_limit if team_limit is None else team_limit

    banned_ids = set(banned)
    locked_ids = set(locked)
    pool = [
        projection
        for projection in projections
        if (not available_only or projection.player.available)
        and projection.player.id not in banned_ids
    ]
    pool_ids = {projection.player.id for projection in pool}
    missing = locked_ids - pool_ids
    if missing:
        raise ValueError(f"Locked players are unavailable or banned: {sorted(missing)}")

    n = len(pool)
    if n < rules.squad_size:
        raise ValueError(f"Only {n} selectable players, need {rules.squad_size}")

    expected = np.array([p.expected_points for p in pool], dtype=float)
    if risk > 0:
        points = np.array(
            [
                p.expected_points + risk * max(0.0, p.ceiling - p.expected_points)
                for p in pool
            ],
            dtype=float,
        )
    else:
        points = expected
    costs = np.array([p.player.cost for p in pool], dtype=float)

    # Variables: x_i (squad), s_i (starting XI), c_i (captain) for each player i.
    objective = np.zeros(3 * n)
    objective[:n] = -1e-6 * costs  # tie-break towards cheaper squads
    objective[n : 2 * n] = -points
    objective[2 * n :] = -expected  # the captain is always the best expected starter

    constraints: list[Constraint] = []

    def add(cols: Sequence[int], values: Sequence[float], lb: float, ub: float) -> None:
        constraints.append((list(cols), list(values), lb, ub))

    squad_cols = list(range(n))
    start_cols = list(range(n, 2 * n))
    captain_cols = list(range(2 * n, 3 * n))

    add(squad_cols, [1.0] * n, rules.squad_size, rules.squad_size)
    add(start_cols, [1.0] * n, rules.squad_play, rules.squad_play)
    add(captain_cols, [1.0] * n, 1, 1)

    for position in POSITIONS:
        idx = [i for i, p in enumerate(pool) if p.player.position == position]
        add(idx, [1.0] * len(idx), rules.squad_select[position], rules.squad_select[position])
        start_idx = [n + i for i in idx]
        add(start_idx, [1.0] * len(start_idx), rules.min_play[position], rules.max_play[position])

    for team_id in bootstrap.teams:
        idx = [i for i, p in enumerate(pool) if p.player.team_id == team_id]
        if idx:
            add(idx, [1.0] * len(idx), 0, team_limit)

    add(squad_cols, costs.tolist(), float("-inf"), budget)

    # Starting players must be in the squad and the captain must start.
    for i in range(n):
        add([i, n + i], [1.0, -1.0], 0, float("inf"))
        add([n + i, 2 * n + i], [1.0, -1.0], 0, float("inf"))

    for i, projection in enumerate(pool):
        if projection.player.id in locked_ids:
            add([i], [1.0], 1, 1)

    solution = _solve_milp(objective, constraints, 3 * n, time_limit=time_limit)

    x = solution[:n]
    s = solution[n : 2 * n]
    c = solution[2 * n :]

    squad = [pool[i] for i in range(n) if x[i] > 0.5]
    starting = [pool[i] for i in range(n) if s[i] > 0.5]
    captain_projection = pool[int(np.argmax(c))]
    captain = captain_projection.player
    starting_ids = {p.player.id for p in starting}

    starting.sort(key=lambda p: (POSITION_ORDER[p.player.position], -p.expected_points))
    bench = [p for p in squad if p.player.id not in starting_ids]
    bench.sort(key=lambda p: (p.player.position != "GKP", -p.expected_points))

    vice_candidates = [p for p in starting if p.player.id != captain.id]
    vice_captain = max(vice_candidates, key=lambda p: p.expected_points).player

    counts = {pos: 0 for pos in ("DEF", "MID", "FWD")}
    for projection in starting:
        if projection.player.position in counts:
            counts[projection.player.position] += 1

    score_by_id = {pool[i].player.id: float(points[i]) for i in range(n)}
    return SquadChoice(
        squad=tuple(p.player for p in squad),
        starting_xi=tuple(p.player for p in starting),
        bench=tuple(p.player for p in bench),
        captain=captain,
        vice_captain=vice_captain,
        formation=f"{counts['DEF']}-{counts['MID']}-{counts['FWD']}",
        cost=sum(p.player.cost for p in squad),
        expected_points=float(
            sum(p.expected_points for p in starting) + captain_projection.expected_points
        ),
        squad_points=float(sum(p.expected_points for p in squad)),
        objective_points=float(
            sum(score_by_id[p.player.id] for p in starting)
            + captain_projection.expected_points
        ),
        risk=risk,
    )


def best_xi(
    players: Sequence[Player],
    points_by_id: Mapping[int, float],
    *,
    rules: Rules,
    team_limit: int | None = None,
    time_limit: float = 60.0,
) -> BestXI:
    """Hindsight best legal starting XI and captain from actual points (no budget limit)."""
    team_limit = rules.team_limit if team_limit is None else team_limit
    pool = [player for player in players if player.id in points_by_id]
    if not pool:
        return BestXI((), None, 0.0)

    n = len(pool)
    points = np.array([points_by_id[p.id] for p in pool], dtype=float)
    objective = np.concatenate([-points, -points])

    constraints: list[Constraint] = []

    def add(cols: Sequence[int], values: Sequence[float], lb: float, ub: float) -> None:
        constraints.append((list(cols), list(values), lb, ub))

    start_cols = list(range(n))
    captain_cols = list(range(n, 2 * n))

    add(start_cols, [1.0] * n, rules.squad_play, rules.squad_play)
    for position in POSITIONS:
        idx = [i for i, p in enumerate(pool) if p.position == position]
        add(idx, [1.0] * len(idx), rules.min_play[position], rules.max_play[position])

    team_ids = sorted({p.team_id for p in pool})
    for team_id in team_ids:
        idx = [i for i, p in enumerate(pool) if p.team_id == team_id]
        add(idx, [1.0] * len(idx), 0, team_limit)

    add(captain_cols, [1.0] * n, 1, 1)
    for i in range(n):
        add([i, n + i], [1.0, -1.0], 0, float("inf"))

    solution = _solve_milp(objective, constraints, 2 * n, time_limit=time_limit)

    starting = [pool[i] for i in range(n) if solution[i] > 0.5]
    captain = pool[int(np.argmax(solution[n:]))]
    total = sum(points_by_id[p.id] for p in starting) + points_by_id[captain.id]
    starting.sort(key=lambda p: (POSITION_ORDER[p.position], -points_by_id[p.id]))
    return BestXI(tuple(starting), captain, float(total))


def load_projections(
    client: FPLClient,
    *,
    gameweek: int | None = None,
    horizon: int = 1,
    refresh: bool = False,
) -> tuple[Bootstrap, int, list[Projection]]:
    """Fetch bootstrap/fixtures and build projections for a gameweek."""
    bootstrap = client.bootstrap(refresh=refresh)
    fixtures = client.fixtures(refresh=refresh)
    event = bootstrap.next_gameweek.id if gameweek is None else gameweek
    history = load_history(
        client, bootstrap, fixtures, target_event=event, refresh=refresh
    )
    projections = project(bootstrap, fixtures, event, horizon=horizon, history=history)
    return bootstrap, event, projections
