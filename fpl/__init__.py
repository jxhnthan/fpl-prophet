"""Fantasy Premier League squad optimisation and weekly prediction tracking.

Modules:
    api       cached client for the public FPL JSON API
    models    typed views over the bootstrap and fixtures payloads
    model     expected-points projections and MILP squad optimiser
    tracking  snapshot storage and evaluation against actual results
    server    JSON API and the built React dashboard, with weekly auto-refresh
    cli       command-line entry point (`python -m fpl` or `fpl`)
"""

from .api import FPLClient
from .model import Projection, SquadChoice, load_projections, optimise, project
from .tracking import (
    GameweekBenchmark,
    GameweekEvaluation,
    SnapshotStore,
    build_snapshot,
    evaluate_snapshot,
    optimise_snapshot,
    take_snapshot,
    track,
)

__all__ = [
    "FPLClient",
    "GameweekBenchmark",
    "GameweekEvaluation",
    "Projection",
    "SnapshotStore",
    "SquadChoice",
    "build_snapshot",
    "evaluate_snapshot",
    "load_projections",
    "optimise",
    "optimise_snapshot",
    "project",
    "take_snapshot",
    "track",
]
