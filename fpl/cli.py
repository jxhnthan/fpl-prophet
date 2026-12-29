"""Command-line interface: `fpl optimise`, `players`, `snapshot`, `track`, `ui`."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Sequence

import requests

from .api import FPLClient
from .model import DEFAULT_RISK, Projection, SquadChoice, load_projections, optimise
from .models import Bootstrap
from .server import DashboardState, serve
from .tracking import SnapshotStore, take_snapshot, track


def _money(tenths: int) -> str:
    return f"£{tenths / 10:.1f}m"


def _signed(value: float, digits: int = 0) -> str:
    return f"{value:+.{digits}f}"


def _pct(value: float | None, digits: int = 1) -> str:
    return "-" if value is None else f"{_signed(value, digits)}%"


def _print_table(headers: Sequence[str], rows: Sequence[Sequence[str]], aligns: str) -> None:
    widths = [
        max(len(headers[i]), *(len(row[i]) for row in rows)) if rows else len(headers[i])
        for i in range(len(headers))
    ]
    for header, width in zip(headers, widths):
        print(header.ljust(width), end="  ")
    print()
    for row in rows:
        for cell, width, align in zip(row, widths, aligns):
            print(cell.rjust(width) if align == "r" else cell.ljust(width), end="  ")
        print()


def _player_rows(
    projections: Sequence[Projection],
    bootstrap: Bootstrap,
    *,
    markers: dict[int, str] | None = None,
) -> list[list[str]]:
    markers = markers or {}
    return [
        [
            p.player.position,
            p.player.name,
            bootstrap.team(p.player.team_id).short_name,
            _money(p.player.cost),
            f"{p.expected_points:.2f}",
            f"{p.difficulty:.1f}",
            p.opponent,
            markers.get(p.player.id, ""),
        ]
        for p in projections
    ]


def _resolve_names(bootstrap: Bootstrap, names: Sequence[str]) -> set[int]:
    resolved: set[int] = set()
    for name in names:
        needle = name.strip().lower()
        matches = [
            p for p in bootstrap.players if needle in p.name.lower() or needle in p.second_name.lower()
        ]
        if not matches:
            raise ValueError(f"No player matches {name!r}")
        if len(matches) > 1:
            options = ", ".join(sorted(p.name for p in matches))
            raise ValueError(f"{name!r} is ambiguous: {options}")
        resolved.add(matches[0].id)
    return resolved


def _cmd_optimise(args: argparse.Namespace) -> int:
    client = FPLClient()
    bootstrap, event, projections = load_projections(
        client, gameweek=args.gw, horizon=args.horizon, refresh=args.refresh
    )
    banned = _resolve_names(bootstrap, args.ban)
    locked = _resolve_names(bootstrap, args.lock)
    budget = int(round(args.budget * 10)) if args.budget is not None else bootstrap.rules.budget

    choice: SquadChoice = optimise(
        bootstrap, projections, budget=budget, banned=banned, locked=locked, risk=args.risk
    )
    by_id = {p.player.id: p for p in projections}
    gameweek = bootstrap.gameweek(event)

    print(
        f"Gameweek {event} · deadline {gameweek.deadline_time} · horizon {args.horizon} · "
        f"risk {args.risk:.0%}"
    )
    print(
        f"Formation {choice.formation} · Cost {_money(choice.cost)} · "
        f"Bank {_money(budget - choice.cost)} · "
        f"Projected {choice.expected_points:.2f} pts (risk-adjusted {choice.objective_points:.2f})"
    )
    print()

    markers = {choice.captain.id: "(C)", choice.vice_captain.id: "(V)"}
    headers = ["Pos", "Player", "Team", "Price", "xPts", "FDR", "Fixture", ""]

    print("Starting XI")
    _print_table(
        headers,
        _player_rows([by_id[p.id] for p in choice.starting_xi], bootstrap, markers=markers),
        "lrlrrrll",
    )
    print()
    print("Bench")
    _print_table(
        headers,
        _player_rows([by_id[p.id] for p in choice.bench], bootstrap, markers=markers),
        "lrlrrrll",
    )
    return 0


def _cmd_players(args: argparse.Namespace) -> int:
    client = FPLClient()
    bootstrap, event, projections = load_projections(
        client, gameweek=args.gw, horizon=args.horizon, refresh=args.refresh
    )
    if args.search:
        needle = args.search.lower()
        projections = [
            p
            for p in projections
            if needle in p.player.name.lower() or needle in p.player.second_name.lower()
        ]
    print(f"Gameweek {event} · horizon {args.horizon} · top {args.top}")
    rows = [
        [
            p.player.position,
            p.player.name,
            bootstrap.team(p.player.team_id).short_name,
            _money(p.player.cost),
            f"{p.player.selected_by:.1f}%",
            f"{p.difficulty:.1f}",
            f"{p.expected_points:.2f}",
            p.opponent,
        ]
        for p in projections[: args.top]
    ]
    _print_table(
        ["Pos", "Player", "Team", "Price", "Owned", "FDR", "xPts", "Fixture"],
        rows,
        "lrlrrrrl",
    )
    return 0


def _cmd_snapshot(args: argparse.Namespace) -> int:
    client = FPLClient()
    if args.gw is None:
        in_progress = client.bootstrap().in_progress_gameweek
        if in_progress is not None:
            raise ValueError(
                f"GW{in_progress.id} is still in progress; the next gameweek's squad "
                "is launched once it finishes (pass --gw to record a specific gameweek)"
            )
    with SnapshotStore() as store:
        payload = take_snapshot(
            store,
            client,
            gameweek=args.gw,
            horizon=args.horizon,
            risk=args.risk,
            refresh=args.refresh,
        )
    print(
        f"Saved snapshot GW{payload['gameweek']} · {payload['formation']} · "
        f"{_money(payload['cost'])} · risk {payload['risk']:.0%} · "
        f"predicted {payload['expected_points']:.2f} pts"
    )
    for player in payload["starting"]:
        marker = {"captain": "(C)", "vice_captain": "(V)"}.get(player["role"], "")
        print(
            f"  {player['position']:<3} {player['name']:<18} {player['team']:<4} "
            f"{player['expected_points']:5.2f} {marker}"
        )
    return 0


def _cmd_track(args: argparse.Namespace) -> int:
    client = FPLClient()
    with SnapshotStore() as store:
        evaluations = track(store, client, refresh=args.refresh)
    if not evaluations:
        print("No snapshots yet. Run `fpl snapshot` before the gameweek deadline.")
        return 0

    rows = []
    for ev in evaluations:
        label = f"GW{ev.gameweek}{'*' if ev.retrospective else ''}"
        if ev.finished:
            benchmark = ev.benchmark
            rows.append(
                [
                    label,
                    f"{ev.predicted_points:.1f}",
                    str(ev.actual_points),
                    str(ev.average_score),
                    f"{_signed(ev.delta_average)} ({_pct(ev.pct_average)})",
                    f"{benchmark.best_xi_points:.0f}" if benchmark else "-",
                    (
                        f"{_signed(ev.delta_best, 1)} ({_pct(ev.pct_best)})"
                        if ev.delta_best is not None
                        else "-"
                    ),
                    ev.formation,
                    ev.captain_name,
                ]
            )
        else:
            rows.append(
                [
                    label,
                    f"{ev.predicted_points:.1f}",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                    ev.formation,
                    ev.captain_name,
                ]
            )
    _print_table(
        ["GW", "Pred", "Actual", "Avg", "vsAvg", "BestXI", "vsBest", "Form", "Captain"],
        rows,
        "lrrrrrrll",
    )
    if any(ev.retrospective for ev in evaluations):
        print("* snapshot taken after the deadline (projection had hindsight)")

    finished = [ev for ev in evaluations if ev.finished]
    if finished:
        predicted = sum(ev.predicted_points for ev in finished)
        actual = sum(ev.actual_points for ev in finished)
        average = sum(ev.average_score for ev in finished)
        best = sum(ev.benchmark.best_xi_points for ev in finished if ev.benchmark)
        best_squad = sum(ev.benchmark.best_squad_points for ev in finished if ev.benchmark)
        print()
        avg_pct = (actual - average) / average * 100 if average else None
        best_pct = (actual - best) / best * 100 if best else None
        print(
            f"Totals over {len(finished)} finished GW(s): predicted {predicted:.1f} · "
            f"actual {actual} · average {average} ({_signed(actual - average)} pts, "
            f"{_pct(avg_pct)} improvement) · best XI {best:.0f} ({_pct(best_pct)} of ceiling) · "
            f"best £100m squad {best_squad:.0f}"
        )
    return 0


def _cmd_ui(args: argparse.Namespace) -> int:
    host = args.host or os.environ.get("FPL_HOST") or (
        "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    )
    port = args.port if args.port is not None else int(os.environ.get("PORT", "8000"))
    interval = (
        args.refresh_interval
        if args.refresh_interval is not None
        else float(os.environ.get("FPL_REFRESH_INTERVAL", "21600"))
    )

    risk = (
        args.risk
        if args.risk is not None
        else max(0.0, min(1.0, float(os.environ.get("FPL_RISK", str(DEFAULT_RISK)))))
    )

    client = FPLClient()
    store = SnapshotStore()
    state = DashboardState(store, client, risk=risk, refresh_interval=interval)
    server = serve(state, host=host, port=port, refresh_interval=interval)
    bound_host, bound_port = server.server_address[:2]
    print(f"Serving dashboard at http://{bound_host}:{bound_port}", flush=True)
    print(
        f"Risk appetite {risk:.0%} · idle refresh every {interval:.0f}s "
        "(live gameweeks every 5 min). Press Ctrl+C to stop.",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        refresher = getattr(server, "refresher", None)
        if refresher is not None:
            refresher.stop()
        server.shutdown()
        server.server_close()
        store.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fpl", description="Fantasy Premier League squad optimiser"
    )
    sub = parser.add_subparsers(dest="command")

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--gw", type=int, default=None, help="gameweek to project (default: next)")
        p.add_argument("--horizon", type=int, default=1, help="number of gameweeks to blend")
        p.add_argument("--refresh", action="store_true", help="ignore cached API responses")

    optimise_parser = sub.add_parser(
        "optimise", aliases=["optimize"], help="optimise a squad for a gameweek"
    )
    add_common(optimise_parser)
    optimise_parser.add_argument("--budget", type=float, default=None, help="budget in £m")
    optimise_parser.add_argument("--ban", action="append", default=[], metavar="NAME")
    optimise_parser.add_argument("--lock", action="append", default=[], metavar="NAME")
    optimise_parser.add_argument(
        "--risk",
        type=float,
        default=DEFAULT_RISK,
        help="risk appetite 0-1 (default 0.5): 0 = expected points, 1 = chase historical ceilings",
    )
    optimise_parser.set_defaults(func=_cmd_optimise)

    players_parser = sub.add_parser("players", help="list top projected players")
    add_common(players_parser)
    players_parser.add_argument("--top", type=int, default=20)
    players_parser.add_argument("--search", default=None, help="filter by player name")
    players_parser.set_defaults(func=_cmd_players)

    snapshot_parser = sub.add_parser(
        "snapshot", help="record the optimised squad for a gameweek before the deadline"
    )
    add_common(snapshot_parser)
    snapshot_parser.add_argument(
        "--risk",
        type=float,
        default=DEFAULT_RISK,
        help="risk appetite 0-1 (default 0.5): 0 = expected points, 1 = chase historical ceilings",
    )
    snapshot_parser.set_defaults(func=_cmd_snapshot)

    track_parser = sub.add_parser(
        "track", help="compare saved snapshots against actual FPL results"
    )
    track_parser.add_argument("--refresh", action="store_true", help="ignore cached API responses")
    track_parser.set_defaults(func=_cmd_track)

    ui_parser = sub.add_parser("ui", help="serve the tracking dashboard in the browser")
    ui_parser.add_argument("--host", default=None, help="bind address (default: $FPL_HOST or 127.0.0.1)")
    ui_parser.add_argument(
        "--port", type=int, default=None, help="port (default: $PORT or 8000)"
    )
    ui_parser.add_argument(
        "--refresh-interval",
        type=float,
        default=None,
        help="idle seconds between automatic refresh checks (default: $FPL_REFRESH_INTERVAL or 21600); "
        "live gameweeks refresh every 5 minutes",
    )
    ui_parser.add_argument(
        "--risk",
        type=float,
        default=None,
        help="default risk appetite 0-1 for new snapshots (default: $FPL_RISK or 0.5)",
    )
    ui_parser.set_defaults(func=_cmd_ui)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    commands = {
        "optimise",
        "optimize",
        "players",
        "snapshot",
        "track",
        "ui",
        "-h",
        "--help",
    }
    if not argv or argv[0] not in commands:
        argv = ["optimise", *argv]
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except (requests.RequestException, ValueError, RuntimeError, KeyboardInterrupt) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
