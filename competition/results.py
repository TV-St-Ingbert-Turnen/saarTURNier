"""Public results (spec §9.2): the team ranking and the individual results.

Only published routines are loaded: those of rotations that have ended (§9.1).
The rotation selector narrows them further to rotations 1 .. the selected one;
counting routines, subtotals and ranks are computed on that set with `rules.py`.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from django.utils.text import slugify

from competition import rules
from competition.models import Competition, Gymnast, Routine, Team
from competition.rules import APPARATUS_PAIRS, PAIR_NUMBERS, RESULT_COLUMNS, Apparatus, Gender, ScoredRoutine

# URL values of the apparatus filter, e.g. "boden", "schwebebalken".
COLUMN_SLUGS = [slugify(name) for name, _ in RESULT_COLUMNS]


@dataclass
class Published:
    """A competition's routines of rotations 1 .. latest_rotation, loaded once per request.

    For visitors these are the published ones; organizers also see the active rotation.
    """

    competition: Competition
    teams: list[Team]
    routines: list[Routine]
    rotation_of: dict  # routine pk -> rotation
    latest_rotation: int

    def fingerprint(self, *extra) -> str:
        """Changes whenever anything shown publicly changes; used as the ETag, so that
        polling browsers get "304 Not Modified" while nothing was published (§10)."""
        c = self.competition
        parts = (
            c.pk, c.name, str(c.date), c.state, c.ended_rotations, c.num_groups,
            [(t.pk, t.name, t.group, [(g.pk, g.name, g.gender) for g in t.gymnasts.all()]) for t in self.teams],
            sorted((str(r.pk), r.gymnast_id, r.apparatus, r.difficulty, r.execution, r.neutral) for r in self.routines),
            extra,
        )
        return fingerprint_of(parts)

    def up_to(self, rotation: int) -> list[Routine]:
        return [r for r in self.routines if self.rotation_of[r.pk] <= rotation]


def fingerprint_of(parts) -> str:
    """A short hash of plain data (tuples, lists, strings, numbers), for ETags."""
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:32]


def load_published(competition: Competition) -> Published:
    """The published routines (§9.1): those of rotations that have ended."""
    return load_up_to(competition, competition.status.latest_published_rotation)


def load_entered(competition: Competition) -> Published:
    """All routines entered so far, including the active rotation (organizers only)."""
    status = competition.status
    return load_up_to(competition, status.active_rotation or status.latest_published_rotation)


def load_up_to(competition: Competition, latest: int) -> Published:
    teams = list(competition.teams.order_by("name").prefetch_related("gymnasts"))
    groups = {team.pk: team.group for team in teams}
    routines, rotation_of = [], {}
    if latest:
        for routine in Routine.objects.filter(gymnast__team__competition=competition).select_related("gymnast"):
            rotation = rules.rotation_of_routine(groups[routine.gymnast.team_id], Apparatus(routine.apparatus))
            if rotation <= latest:
                routines.append(routine)
                rotation_of[routine.pk] = rotation
    return Published(competition, teams, routines, rotation_of, latest)


def _scored(routines: list[Routine]) -> list[ScoredRoutine]:
    return [ScoredRoutine(r.pk, r.gymnast.team_id, Apparatus(r.apparatus), r.total) for r in routines]


def selected_rotation(value: str, latest: int) -> tuple[int, str]:
    """The rotation selector (§9.2): default and maximum is the latest rotation shown.
    Returns the rotation and the URL value ("" while following the latest one)."""
    if value.isdigit() and 1 <= int(value) < latest:
        return int(value), value
    return latest, ""


# --- Team ranking ---------------------------------------------------------------


@dataclass
class RankingRow:
    rank: int
    team: Team
    pair_totals: list[str]  # in pair order 1-4
    total: str


def ranking(published: Published, rotation: int) -> list[RankingRow]:
    teams = {team.pk: team for team in published.teams}
    standings = rules.standings(list(teams), _scored(published.up_to(rotation)))
    return [
        RankingRow(
            rank=standing.rank,
            team=teams[standing.team],
            pair_totals=[rules.format_score(standing.pair_totals[pair]) for pair in PAIR_NUMBERS],
            total=rules.format_score(standing.total),
        )
        for standing in standings
    ]


# --- Individual results ---------------------------------------------------------


@dataclass
class ResultCell:
    apparatus: Apparatus | None  # None: no apparatus for this gender in this column
    routine: Routine | None = None
    counting: bool = False
    current: bool = False  # performed in the selected rotation (highlighted, §9.2)

    def _score(self, name: str) -> str:
        return rules.format_score(getattr(self.routine, name)) if self.routine else ""

    @property
    def d(self) -> str:
        return self._score("difficulty")

    @property
    def e(self) -> str:
        return self._score("execution")

    @property
    def nd(self) -> str:
        return self._score("neutral")

    @property
    def total(self) -> str:
        return self._score("total")


@dataclass
class ResultRow:
    gymnast: Gymnast
    cells: list[ResultCell]


@dataclass
class TeamResult:
    rank: int
    team: Team
    total: str
    pair_totals: list[tuple[str, str]]  # (pair label, subtotal)
    column_totals: list[str]  # per shown column: sum of its counting routines
    rows: list[ResultRow]


def individual_results(published: Published, rotation: int, columns: list[int]) -> list[TeamResult]:
    """One entry per team, ordered by rank; rows only for gymnasts with an apparatus in the
    shown columns (all of them unless the apparatus filter is used)."""
    routines = published.up_to(rotation)
    scored = _scored(routines)
    counting = rules.counting_routines(scored)
    by_cell = {(r.gymnast_id, r.apparatus): r for r in routines}
    teams = {team.pk: team for team in published.teams}

    results = []
    for standing in rules.standings(list(teams), scored):
        team = teams[standing.team]
        rows = []
        for gymnast in sorted(team.gymnasts.all(), key=lambda g: (g.gender != Gender.WOMEN, g.name)):
            cells = []
            for column in columns:
                apparatus = rules.column_apparatus(column, Gender(gymnast.gender))
                routine = by_cell.get((gymnast.pk, apparatus.value)) if apparatus else None
                cells.append(
                    ResultCell(
                        apparatus=apparatus,
                        routine=routine,
                        counting=routine is not None and routine.pk in counting,
                        current=routine is not None and published.rotation_of[routine.pk] == rotation,
                    )
                )
            if any(cell.apparatus for cell in cells):
                rows.append(ResultRow(gymnast, cells))

        team_routines = [r for r in routines if r.gymnast.team_id == team.pk and r.pk in counting]
        column_totals = [
            rules.format_score(sum(r.total for r in team_routines if Apparatus(r.apparatus) in RESULT_COLUMNS[c][1]))
            for c in columns
        ]
        results.append(
            TeamResult(
                rank=standing.rank,
                team=team,
                total=rules.format_score(standing.total),
                pair_totals=[
                    (APPARATUS_PAIRS[pair].label, rules.format_score(standing.pair_totals[pair])) for pair in PAIR_NUMBERS
                ],
                column_totals=column_totals,
                rows=rows,
            )
        )
    return results
