"""Typed views over the Fantasy Premier League bootstrap and fixtures data."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

Position = Literal["GKP", "DEF", "MID", "FWD"]

POSITION_NAMES: dict[int, Position] = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, slots=True)
class Team:
    id: int
    code: int
    name: str
    short_name: str
    strength_home: int
    strength_away: int
    attack_home: int
    attack_away: int
    defence_home: int
    defence_away: int

    def attack(self, *, home: bool) -> int:
        specific = self.attack_home if home else self.attack_away
        return specific or (self.strength_home if home else self.strength_away) or 3

    def defence(self, *, home: bool) -> int:
        specific = self.defence_home if home else self.defence_away
        return specific or (self.strength_home if home else self.strength_away) or 3

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> Team:
        return cls(
            id=raw["id"],
            code=_int(raw.get("code")),
            name=raw["name"],
            short_name=raw["short_name"],
            strength_home=_int(raw.get("strength_overall_home")),
            strength_away=_int(raw.get("strength_overall_away")),
            attack_home=_int(raw.get("strength_attack_home")),
            attack_away=_int(raw.get("strength_attack_away")),
            defence_home=_int(raw.get("strength_defence_home")),
            defence_away=_int(raw.get("strength_defence_away")),
        )


@dataclass(frozen=True, slots=True)
class Player:
    id: int
    code: int
    first_name: str
    second_name: str
    web_name: str
    team_id: int
    position: Position
    cost: int  # tenths of a million
    status: str
    chance_of_playing: int  # 0-100, already defaulted to 0 when unavailable
    news: str
    minutes: int
    starts: int
    goals_scored: int
    assists: int
    clean_sheets: int
    saves: int
    bonus: int
    bps: int
    yellow_cards: int
    red_cards: int
    own_goals: int
    penalties_missed: int
    penalties_saved: int
    expected_goals_per_90: float
    expected_assists_per_90: float
    expected_goals_conceded_per_90: float
    saves_per_90: float
    defensive_contribution_per_90: float
    penalty_taker: bool
    set_piece_taker: bool
    selected_by: float
    ep_next: float

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> Player:
        cop = raw.get("chance_of_playing_next_round")
        return cls(
            id=raw["id"],
            code=raw["code"],
            first_name=raw["first_name"],
            second_name=raw["second_name"],
            web_name=raw["web_name"],
            team_id=raw["team"],
            position=POSITION_NAMES[raw["element_type"]],
            cost=_int(raw.get("now_cost")),
            status=raw.get("status", "a"),
            chance_of_playing=100 if cop is None else _int(cop),
            news=raw.get("news") or "",
            minutes=_int(raw.get("minutes")),
            starts=_int(raw.get("starts")),
            goals_scored=_int(raw.get("goals_scored")),
            assists=_int(raw.get("assists")),
            clean_sheets=_int(raw.get("clean_sheets")),
            saves=_int(raw.get("saves")),
            bonus=_int(raw.get("bonus")),
            bps=_int(raw.get("bps")),
            yellow_cards=_int(raw.get("yellow_cards")),
            red_cards=_int(raw.get("red_cards")),
            own_goals=_int(raw.get("own_goals")),
            penalties_missed=_int(raw.get("penalties_missed")),
            penalties_saved=_int(raw.get("penalties_saved")),
            expected_goals_per_90=_float(raw.get("expected_goals_per_90")),
            expected_assists_per_90=_float(raw.get("expected_assists_per_90")),
            expected_goals_conceded_per_90=_float(raw.get("expected_goals_conceded_per_90")),
            saves_per_90=_float(raw.get("saves_per_90")),
            defensive_contribution_per_90=_float(raw.get("defensive_contribution_per_90")),
            penalty_taker=bool(raw.get("penalties_order")),
            set_piece_taker=bool(
                raw.get("corners_and_indirect_freekicks_order")
                or raw.get("direct_freekicks_order")
            ),
            selected_by=_float(raw.get("selected_by_percent")),
            ep_next=_float(raw.get("ep_next")),
        )

    @property
    def name(self) -> str:
        return self.web_name or f"{self.first_name} {self.second_name}"

    @property
    def available(self) -> bool:
        return self.status == "a" and self.chance_of_playing > 0


@dataclass(frozen=True, slots=True)
class Fixture:
    id: int
    event: int | None
    team_h: int
    team_a: int
    team_h_difficulty: int
    team_a_difficulty: int
    kickoff_time: str | None
    finished: bool
    team_h_score: int | None = None
    team_a_score: int | None = None
    started: bool = False

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> Fixture:
        return cls(
            id=raw["id"],
            event=raw.get("event"),
            team_h=raw["team_h"],
            team_a=raw["team_a"],
            team_h_difficulty=_int(raw.get("team_h_difficulty"), 3),
            team_a_difficulty=_int(raw.get("team_a_difficulty"), 3),
            kickoff_time=raw.get("kickoff_time"),
            finished=bool(raw.get("finished")),
            team_h_score=_optional_int(raw.get("team_h_score")),
            team_a_score=_optional_int(raw.get("team_a_score")),
            started=bool(raw.get("started")),
        )


@dataclass(frozen=True, slots=True)
class Gameweek:
    id: int
    name: str
    deadline_time: str | None
    finished: bool
    data_checked: bool
    is_current: bool
    is_next: bool
    is_previous: bool
    average_score: int

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> Gameweek:
        return cls(
            id=raw["id"],
            name=raw["name"],
            deadline_time=raw.get("deadline_time"),
            finished=bool(raw.get("finished")),
            data_checked=bool(raw.get("data_checked")),
            is_current=bool(raw.get("is_current")),
            is_next=bool(raw.get("is_next")),
            is_previous=bool(raw.get("is_previous")),
            average_score=_int(raw.get("average_entry_score")),
        )


@dataclass(frozen=True, slots=True)
class Rules:
    squad_size: int
    squad_play: int
    team_limit: int
    budget: int  # tenths of a million
    squad_select: dict[Position, int]
    min_play: dict[Position, int]
    max_play: dict[Position, int]

    @classmethod
    def from_api(cls, settings: dict[str, Any], element_types: list[dict[str, Any]]) -> Rules:
        return cls(
            squad_size=_int(settings.get("squad_squadsize"), 15),
            squad_play=_int(settings.get("squad_squadplay"), 11),
            team_limit=_int(settings.get("squad_team_limit"), 3),
            budget=_int(settings.get("squad_total_spend"), 1000),
            squad_select={
                POSITION_NAMES[t["id"]]: _int(t.get("squad_select")) for t in element_types
            },
            min_play={POSITION_NAMES[t["id"]]: _int(t.get("squad_min_play")) for t in element_types},
            max_play={POSITION_NAMES[t["id"]]: _int(t.get("squad_max_play")) for t in element_types},
        )


@dataclass(frozen=True, slots=True)
class Bootstrap:
    teams: dict[int, Team]
    players: tuple[Player, ...]
    gameweeks: tuple[Gameweek, ...]
    rules: Rules

    def team(self, team_id: int) -> Team:
        return self.teams[team_id]

    @property
    def next_gameweek(self) -> Gameweek:
        for gw in self.gameweeks:
            if gw.is_next:
                return gw
        for gw in self.gameweeks:
            if not gw.finished:
                return gw
        return self.gameweeks[-1]

    @property
    def in_progress_gameweek(self) -> Gameweek | None:
        """The gameweek currently being played, if any.

        FPL sets ``is_current`` on the gameweek as soon as its deadline passes
        and clears it once the next gameweek begins, so a live gameweek is
        ``is_current`` and not yet ``finished``. As a fallback, any unfinished
        gameweek before :attr:`next_gameweek` is treated as still in progress.
        """
        for gw in self.gameweeks:
            if gw.is_current and not gw.finished:
                return gw
        next_gw = self.next_gameweek
        for gw in self.gameweeks:
            if gw.id < next_gw.id and not gw.finished:
                return gw
        return None

    def gameweek(self, gw_id: int) -> Gameweek:
        return next(gw for gw in self.gameweeks if gw.id == gw_id)
