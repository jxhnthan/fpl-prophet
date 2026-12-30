"""Snapshot persistence and evaluation against actual FPL results."""

from __future__ import annotations

import json
import math
import os
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Collection, Mapping, Sequence

from .api import FPLClient
from .model import DEFAULT_RISK, Projection, SquadChoice, best_xi, load_projections, optimise
from .models import Bootstrap, Fixture

DEFAULT_DATA_DIR = Path(os.environ.get("FPL_DATA_DIR", Path.cwd() / "data"))
DEFAULT_DB_NAME = "fpl.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    gameweek   INTEGER PRIMARY KEY,
    created_at  TEXT NOT NULL,
    payload     TEXT NOT NULL
);
"""


def _player_payload(
    projection: Projection, bootstrap: Bootstrap, role: str, risk: float = 0.0
) -> dict[str, Any]:
    player = projection.player
    uplift = risk * max(0.0, projection.ceiling - projection.expected_points)
    return {
        "id": player.id,
        "name": player.name,
        "position": player.position,
        "team": bootstrap.team(player.team_id).short_name,
        "team_code": bootstrap.team(player.team_id).code,
        "cost": player.cost,
        "expected_points": round(projection.expected_points, 3),
        "ceiling": round(projection.ceiling, 3),
        "risk_uplift": round(uplift, 3),
        "opponent": projection.opponent,
        "difficulty": projection.difficulty,
        "role": role,
    }


class SnapshotStore:
    def __init__(self, database: Path | str | None = None) -> None:
        if database is None:
            database = DEFAULT_DATA_DIR / DEFAULT_DB_NAME
        self.path = Path(database)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.revision = 0
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA busy_timeout=5000")
        self._connection.executescript(SCHEMA)
        self._connection.commit()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> SnapshotStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def save(self, gameweek: int, payload: dict[str, Any]) -> None:
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            self._connection.execute(
                "INSERT INTO snapshots (gameweek, created_at, payload) VALUES (?, ?, ?) "
                "ON CONFLICT(gameweek) DO UPDATE SET created_at = excluded.created_at, payload = excluded.payload",
                (gameweek, created_at, json.dumps(payload)),
            )
            self._connection.commit()
            self.revision += 1

    def get(self, gameweek: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT gameweek, created_at, payload FROM snapshots WHERE gameweek = ?",
                (gameweek,),
            ).fetchone()
        if row is None:
            return None
        return {"gameweek": row["gameweek"], "created_at": row["created_at"], **json.loads(row["payload"])}

    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT gameweek, created_at, payload FROM snapshots ORDER BY gameweek"
            ).fetchall()
        return [
            {"gameweek": row["gameweek"], "created_at": row["created_at"], **json.loads(row["payload"])}
            for row in rows
        ]


def build_snapshot(
    bootstrap: Bootstrap,
    projections: list[Projection],
    choice: SquadChoice,
    *,
    gameweek: int,
    horizon: int,
) -> dict[str, Any]:
    by_id = {projection.player.id: projection for projection in projections}
    starting_ids = {player.id for player in choice.starting_xi}

    def entry(player_id: int) -> dict[str, Any]:
        if player_id == choice.captain.id:
            role = "captain"
        elif player_id == choice.vice_captain.id:
            role = "vice_captain"
        elif player_id in starting_ids:
            role = "starting"
        else:
            role = "bench"
        return _player_payload(by_id[player_id], bootstrap, role, choice.risk)

    return {
        "gameweek": gameweek,
        "horizon": horizon,
        "risk": round(choice.risk, 3),
        "cost": choice.cost,
        "formation": choice.formation,
        "expected_points": round(choice.expected_points, 3),
        "objective_points": round(choice.objective_points, 3),
        "squad_points": round(choice.squad_points, 3),
        "captain_id": choice.captain.id,
        "vice_captain_id": choice.vice_captain.id,
        "starting": [entry(player.id) for player in choice.starting_xi],
        "bench": [entry(player.id) for player in choice.bench],
        "pool": [
            {"id": projection.player.id, "xp": round(projection.expected_points, 3)}
            for projection in projections
        ],
    }


OUTFIELD_POSITIONS = ("DEF", "MID", "FWD")
FINISHED_LIVE_TTL = 86400


def percentage_change(value: float, baseline: float | None) -> float | None:
    """Relative change from a baseline, in percent (None when the baseline is 0)."""
    if baseline is None or baseline == 0:
        return None
    return round((value - baseline) / abs(baseline) * 100.0, 1)


def formation_valid(starting: Sequence[str]) -> bool:
    counts = {pos: 0 for pos in OUTFIELD_POSITIONS}
    for position in starting:
        if position in counts:
            counts[position] += 1
    return counts["DEF"] + counts["MID"] + counts["FWD"] == 10 and (
        3 <= counts["DEF"] <= 5
        and 2 <= counts["MID"] <= 5
        and 1 <= counts["FWD"] <= 3
    )


def apply_autosubs(
    starting: Sequence[tuple[int, str]],
    bench: Sequence[tuple[int, str]],
    minutes: Mapping[int, int],
    *,
    pending: Collection[int] = (),
) -> tuple[list[int], list[tuple[int, int]]]:
    """Return the final starting ids and (out, in) substitutions per FPL autosub rules.

    Players in ``pending`` have not played yet (their fixture hasn't started), so
    they must not be treated as non-playing and substituted out mid-gameweek.
    """
    starters = list(starting)
    bench_pool = list(bench)
    subs: list[tuple[int, int]] = []
    pending_ids = set(pending)

    def replace_slot(index: int) -> None:
        out_id, position = starters[index]
        for bench_index, (bench_id, bench_position) in enumerate(bench_pool):
            if minutes.get(bench_id, 0) <= 0:
                continue
            if (position == "GKP") != (bench_position == "GKP"):
                continue
            candidate = starters[:index] + [(bench_id, bench_position)] + starters[index + 1 :]
            if not formation_valid([pos for _, pos in candidate]):
                continue
            starters[:] = candidate
            bench_pool.pop(bench_index)
            subs.append((out_id, bench_id))
            break

    for index in range(len(starters)):
        player_id = starters[index][0]
        if player_id in pending_ids:
            continue
        if minutes.get(player_id, 0) <= 0:
            replace_slot(index)

    return [player_id for player_id, _ in starters], subs


@dataclass(frozen=True, slots=True)
class PlayerEvaluation:
    id: int
    name: str
    position: str
    team: str
    team_code: int
    opponent: str
    role: str
    expected_points: float
    ceiling: float
    risk_uplift: float
    actual_points: int
    minutes: int
    in_final_xi: bool
    yet_to_play: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "position": self.position,
            "team": self.team,
            "team_code": self.team_code,
            "opponent": self.opponent,
            "role": self.role,
            "expected_points": self.expected_points,
            "ceiling": self.ceiling,
            "risk_uplift": self.risk_uplift,
            "actual_points": self.actual_points,
            "minutes": self.minutes,
            "in_final_xi": self.in_final_xi,
            "yet_to_play": self.yet_to_play,
        }


@dataclass(frozen=True, slots=True)
class BestXIPlayer:
    id: int
    name: str
    position: str
    team: str
    team_code: int
    points: int
    is_captain: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "position": self.position,
            "team": self.team,
            "team_code": self.team_code,
            "points": self.points,
            "is_captain": self.is_captain,
        }


@dataclass(frozen=True, slots=True)
class GameweekBenchmark:
    best_xi_points: float
    best_squad_points: float
    best_xi_captain: str
    best_xi: tuple[BestXIPlayer, ...]


@dataclass(frozen=True, slots=True)
class GameweekEvaluation:
    gameweek: int
    created_at: str
    finished: bool
    is_current: bool
    live: bool
    retrospective: bool
    risk: float
    formation: str
    cost: int
    predicted_points: float
    objective_points: float
    actual_points: int
    actual_raw_points: int
    average_score: int
    captain_id: int
    captain_name: str
    captain_points: int
    vice_captain_name: str
    effective_captain_id: int
    effective_captain_name: str
    substitutions: list[tuple[int, int]] = field(default_factory=list)
    starting: list[PlayerEvaluation] = field(default_factory=list)
    bench: list[PlayerEvaluation] = field(default_factory=list)
    benchmark: GameweekBenchmark | None = None
    diagnostics: dict[str, float] | None = None
    live_points: dict[int, int] = field(default_factory=dict, repr=False, compare=False)

    @property
    def delta_average(self) -> int:
        return self.actual_points - self.average_score

    @property
    def delta_predicted(self) -> float:
        return self.actual_points - self.predicted_points

    @property
    def delta_best(self) -> float | None:
        if self.benchmark is None:
            return None
        return self.actual_points - self.benchmark.best_xi_points

    @property
    def pct_average(self) -> float | None:
        if not self.finished:
            return None
        return percentage_change(self.actual_points, self.average_score)

    @property
    def pct_predicted(self) -> float | None:
        if not (self.finished or self.live):
            return None
        return percentage_change(self.actual_points, self.predicted_points)

    @property
    def pct_best(self) -> float | None:
        if self.benchmark is None:
            return None
        return percentage_change(self.actual_points, self.benchmark.best_xi_points)

    def to_dict(self) -> dict[str, Any]:
        return {
            "gameweek": self.gameweek,
            "created_at": self.created_at,
            "finished": self.finished,
            "is_current": self.is_current,
            "live": self.live,
            "retrospective": self.retrospective,
            "risk": self.risk,
            "formation": self.formation,
            "cost": self.cost,
            "predicted_points": self.predicted_points,
            "objective_points": self.objective_points,
            "actual_points": self.actual_points,
            "actual_raw_points": self.actual_raw_points,
            "average_score": self.average_score,
            "delta_average": self.delta_average,
            "delta_predicted": round(self.delta_predicted, 2),
            "delta_best": round(self.delta_best, 2) if self.delta_best is not None else None,
            "pct_average": self.pct_average,
            "pct_predicted": self.pct_predicted,
            "pct_best": self.pct_best,
            "best_xi_points": self.benchmark.best_xi_points if self.benchmark else None,
            "best_squad_points": self.benchmark.best_squad_points if self.benchmark else None,
            "best_xi_captain": self.benchmark.best_xi_captain if self.benchmark else None,
            "best_xi": [p.to_dict() for p in self.benchmark.best_xi] if self.benchmark else [],
            "captain_id": self.captain_id,
            "captain_name": self.captain_name,
            "captain_points": self.captain_points,
            "vice_captain_name": self.vice_captain_name,
            "effective_captain_id": self.effective_captain_id,
            "effective_captain_name": self.effective_captain_name,
            "substitutions": [list(pair) for pair in self.substitutions],
            "starting": [p.to_dict() for p in self.starting],
            "bench": [p.to_dict() for p in self.bench],
            "diagnostics": self.diagnostics,
        }


def _average_ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        rank = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = rank
        i = j + 1
    return ranks


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x <= 0 or var_y <= 0:
        return 0.0
    return cov / math.sqrt(var_x * var_y)


def compute_diagnostics(
    snapshot: Mapping[str, Any], live_points: Mapping[int, int]
) -> dict[str, float] | None:
    """Player-level accuracy of a snapshot's projections against actual points."""
    pool = snapshot.get("pool") or []
    if not pool or not live_points:
        return None
    pairs = [
        (float(item["xp"]), float(live_points.get(int(item["id"]), 0))) for item in pool
    ]
    predicted = [p for p, _ in pairs]
    actual = [a for _, a in pairs]
    mae = sum(abs(p - a) for p, a in pairs) / len(pairs)
    rmse = math.sqrt(sum((p - a) ** 2 for p, a in pairs) / len(pairs))
    bias = sum(a - p for p, a in pairs) / len(pairs)
    spearman = _pearson(_average_ranks(predicted), _average_ranks(actual))
    top = sorted(pairs, key=lambda pair: -pair[0])[:20] or [(0.0, 0.0)]
    top20_actual = sum(a for _, a in top) / len(top)
    return {
        "players": len(pairs),
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "bias": round(bias, 3),
        "spearman": round(spearman, 3),
        "top20_actual": round(top20_actual, 2),
    }


def pool_samples(
    snapshot: Mapping[str, Any],
    live_points: Mapping[int, int],
    bootstrap: Bootstrap,
) -> list[dict[str, Any]]:
    """Player-level predicted vs actual points for a snapshot's projection pool."""
    players = {player.id: player for player in bootstrap.players}
    samples: list[dict[str, Any]] = []
    for item in snapshot.get("pool") or []:
        pid = int(item["id"])
        player = players.get(pid)
        team = bootstrap.teams.get(player.team_id) if player is not None else None
        samples.append(
            {
                "id": pid,
                "name": item.get("name") or (player.name if player else str(pid)),
                "position": item.get("position") or (player.position if player else "?"),
                "team": item.get("team") or (team.short_name if team else "-"),
                "cost": int(item.get("cost", player.cost if player else 0)),
                "xp": round(float(item.get("xp", item.get("expected_points", 0.0))), 3),
                "actual": int(live_points.get(pid, 0)),
            }
        )
    return samples


def build_accuracy_report(
    store: SnapshotStore,
    bootstrap: Bootstrap,
    evaluations: Sequence[GameweekEvaluation],
) -> dict[str, Any]:
    """Per-gameweek diagnostics plus pooled player samples for accuracy charts."""
    gameweeks: list[dict[str, Any]] = []
    samples: list[dict[str, Any]] = []
    for ev in evaluations:
        if not ev.finished:
            continue
        snapshot = store.get(ev.gameweek)
        diagnostics = ev.diagnostics or {}
        gw_samples: list[dict[str, Any]] = []
        if snapshot is not None and ev.live_points:
            gw_samples = pool_samples(snapshot, ev.live_points, bootstrap)
            for sample in gw_samples:
                sample["gameweek"] = ev.gameweek
            samples.extend(gw_samples)
        gameweeks.append(
            {
                "gameweek": ev.gameweek,
                "retrospective": ev.retrospective,
                "players": diagnostics.get("players", len(gw_samples)),
                "mae": diagnostics.get("mae"),
                "rmse": diagnostics.get("rmse"),
                "bias": diagnostics.get("bias"),
                "spearman": diagnostics.get("spearman"),
                "top20_actual": diagnostics.get("top20_actual"),
                "predicted_points": ev.predicted_points,
                "actual_points": ev.actual_points,
                "average_score": ev.average_score,
                "best_xi_points": ev.benchmark.best_xi_points if ev.benchmark else None,
            }
        )
    return {"gameweeks": gameweeks, "samples": samples}


def compute_benchmark(
    bootstrap: Bootstrap, live_points: Mapping[int, int]
) -> GameweekBenchmark:
    """Best possible team of the week from actual points, and best legal squad under budget."""
    best = best_xi(bootstrap.players, live_points, rules=bootstrap.rules)
    squad = optimise(
        bootstrap,
        [
            Projection(player, "-", 0.0, float(live_points.get(player.id, 0)))
            for player in bootstrap.players
        ],
        available_only=False,
    )
    captain_id = best.captain.id if best.captain else None
    return GameweekBenchmark(
        best_xi_points=best.total_points,
        best_squad_points=squad.expected_points,
        best_xi_captain=best.captain.name if best.captain else "-",
        best_xi=tuple(
            BestXIPlayer(
                id=player.id,
                name=player.name,
                position=player.position,
                team=bootstrap.team(player.team_id).short_name,
                team_code=bootstrap.team(player.team_id).code,
                points=int(live_points.get(player.id, 0)),
                is_captain=player.id == captain_id,
            )
            for player in best.players
        ),
    )


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _team_ids(bootstrap: Bootstrap) -> tuple[dict[int, int], dict[str, int]]:
    by_code = {team.code: team.id for team in bootstrap.teams.values() if team.code}
    by_name = {team.short_name: team.id for team in bootstrap.teams.values()}
    return by_code, by_name


def _started_teams(
    fixtures: Sequence[Fixture] | None, gameweek: int
) -> dict[int, bool]:
    """Map each team with a fixture in the gameweek to whether any has kicked off."""
    started: dict[int, bool] = {}
    for fixture in fixtures or ():
        if fixture.event != gameweek:
            continue
        has_started = fixture.started or fixture.finished
        for team_id in (fixture.team_h, fixture.team_a):
            started[team_id] = started.get(team_id, False) or has_started
    return started


def evaluate_snapshot(
    snapshot: Mapping[str, Any],
    live: Mapping[int, Mapping[str, Any]],
    bootstrap: Bootstrap,
    *,
    benchmark: GameweekBenchmark | None = None,
    fixtures: Sequence[Fixture] | None = None,
) -> GameweekEvaluation:
    gameweek = int(snapshot["gameweek"])
    live_points = {pid: int(stats.get("total_points", 0)) for pid, stats in live.items()}
    minutes = {pid: int(stats.get("minutes", 0)) for pid, stats in live.items()}

    starting_raw = snapshot["starting"]
    bench_raw = snapshot["bench"]
    starting_pairs = [(p["id"], p["position"]) for p in starting_raw]
    bench_pairs = [(p["id"], p["position"]) for p in bench_raw]

    by_code, by_name = _team_ids(bootstrap)
    started_teams = _started_teams(fixtures, gameweek)

    def is_yet_to_play(raw: Mapping[str, Any]) -> bool:
        if not live:
            return False
        team_id = by_code.get(int(raw.get("team_code", 0) or 0)) or by_name.get(raw.get("team"))
        return (
            team_id is not None
            and team_id in started_teams
            and not started_teams[team_id]
        )

    pending_ids = {
        int(p["id"]) for p in [*starting_raw, *bench_raw] if is_yet_to_play(p)
    }

    final_xi_ids, subs = apply_autosubs(
        starting_pairs, bench_pairs, minutes, pending=pending_ids
    )
    final_set = set(final_xi_ids)

    captain_id = int(snapshot["captain_id"])
    vice_id = int(snapshot["vice_captain_id"])
    captain_played = (
        not live or minutes.get(captain_id, 0) > 0 or captain_id in pending_ids
    )
    effective_captain = captain_id if captain_played else vice_id

    raw_xi_points = sum(live_points.get(pid, 0) for pid, _ in starting_pairs)
    raw_total = raw_xi_points + live_points.get(captain_id, 0)
    actual_total = sum(live_points.get(pid, 0) for pid in final_xi_ids) + live_points.get(
        effective_captain, 0
    )

    names = {int(p["id"]): p["name"] for p in [*starting_raw, *bench_raw]}
    gameweek_info = next((gw for gw in bootstrap.gameweeks if gw.id == gameweek), None)
    if live and benchmark is None:
        benchmark = compute_benchmark(bootstrap, live_points)

    def player_eval(raw: Mapping[str, Any]) -> PlayerEvaluation:
        pid = int(raw["id"])
        return PlayerEvaluation(
            id=pid,
            name=raw["name"],
            position=raw["position"],
            team=raw["team"],
            team_code=int(raw.get("team_code", 0)),
            opponent=raw["opponent"],
            role=raw["role"],
            expected_points=float(raw["expected_points"]),
            ceiling=float(raw.get("ceiling", raw["expected_points"])),
            risk_uplift=float(raw.get("risk_uplift", 0.0)),
            actual_points=live_points.get(pid, 0),
            minutes=minutes.get(pid, 0),
            in_final_xi=pid in final_set,
            yet_to_play=pid in pending_ids,
        )

    created = parse_time(snapshot.get("created_at"))
    deadline = parse_time(gameweek_info.deadline_time) if gameweek_info else None
    retrospective = bool(created and deadline and created > deadline)

    return GameweekEvaluation(
        gameweek=gameweek,
        created_at=snapshot.get("created_at", ""),
        finished=bool(gameweek_info and gameweek_info.finished),
        is_current=bool(gameweek_info and gameweek_info.is_current),
        live=bool(live),
        retrospective=retrospective,
        risk=float(snapshot.get("risk", 0.0)),
        formation=snapshot.get("formation", ""),
        cost=int(snapshot.get("cost", 0)),
        predicted_points=float(snapshot.get("expected_points", 0)),
        objective_points=float(snapshot.get("objective_points", snapshot.get("expected_points", 0))),
        actual_points=actual_total,
        actual_raw_points=raw_total,
        average_score=gameweek_info.average_score if gameweek_info else 0,
        captain_id=captain_id,
        captain_name=names.get(captain_id, str(captain_id)),
        captain_points=live_points.get(captain_id, 0),
        vice_captain_name=names.get(vice_id, str(vice_id)),
        effective_captain_id=effective_captain,
        effective_captain_name=names.get(effective_captain, str(effective_captain)),
        substitutions=subs,
        starting=[player_eval(p) for p in starting_raw],
        bench=[player_eval(p) for p in bench_raw],
        benchmark=benchmark,
        diagnostics=compute_diagnostics(snapshot, live_points),
        live_points=live_points,
    )


def evaluate_all(
    store,
    client: FPLClient,
    bootstrap: Bootstrap,
    *,
    benchmark_cache: dict[int, GameweekBenchmark] | None = None,
    refresh: bool = False,
) -> list[GameweekEvaluation]:
    evaluations: list[GameweekEvaluation] = []
    fixtures_fn = getattr(client, "fixtures", None)
    fixtures = fixtures_fn() if callable(fixtures_fn) else []
    for snapshot in store.all():
        gameweek = int(snapshot["gameweek"])
        gw_info = next((gw for gw in bootstrap.gameweeks if gw.id == gameweek), None)
        live: dict[int, Mapping[str, Any]] = {}
        benchmark: GameweekBenchmark | None = None
        if gw_info is not None and (gw_info.finished or gw_info.is_current):
            live = client.event_live_stats(
                gameweek,
                refresh=refresh and not gw_info.data_checked,
                ttl=FINISHED_LIVE_TTL if gw_info.data_checked else None,
            )
        if live:
            if benchmark_cache is not None and gw_info.finished and gameweek in benchmark_cache:
                benchmark = benchmark_cache[gameweek]
            else:
                live_points = {
                    pid: int(stats.get("total_points", 0)) for pid, stats in live.items()
                }
                benchmark = compute_benchmark(bootstrap, live_points)
                if benchmark_cache is not None and gw_info.finished:
                    benchmark_cache[gameweek] = benchmark
        evaluations.append(
            evaluate_snapshot(
                snapshot, live, bootstrap, benchmark=benchmark, fixtures=fixtures
            )
        )
    return evaluations


def optimise_snapshot(
    client: FPLClient,
    *,
    gameweek: int | None = None,
    horizon: int = 1,
    risk: float = DEFAULT_RISK,
    refresh: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Optimise a squad for a gameweek and build its snapshot without saving it."""
    bootstrap, event, projections = load_projections(
        client, gameweek=gameweek, horizon=horizon, refresh=refresh
    )
    choice: SquadChoice = optimise(bootstrap, projections, risk=risk)
    payload = build_snapshot(
        bootstrap, projections, choice, gameweek=event, horizon=horizon
    )
    return event, payload


def take_snapshot(
    store: SnapshotStore,
    client: FPLClient,
    *,
    gameweek: int | None = None,
    horizon: int = 1,
    risk: float = DEFAULT_RISK,
    refresh: bool = False,
) -> dict[str, Any]:
    """Optimise a squad for a gameweek and persist it as a snapshot."""
    event, payload = optimise_snapshot(
        client, gameweek=gameweek, horizon=horizon, risk=risk, refresh=refresh
    )
    store.save(event, payload)
    return payload


def track(
    store: SnapshotStore,
    client: FPLClient,
    *,
    refresh: bool = False,
    benchmark_cache: dict[int, GameweekBenchmark] | None = None,
) -> list[GameweekEvaluation]:
    """Evaluate every stored snapshot against actual results."""
    bootstrap = client.bootstrap(refresh=refresh)
    return evaluate_all(store, client, bootstrap, benchmark_cache=benchmark_cache)
