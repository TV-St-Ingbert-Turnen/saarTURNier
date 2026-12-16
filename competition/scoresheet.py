"""The organizer's score sheet: one table per team, like the public results (spec §9.2), but editable.

Rows are the team members, columns the six result columns (`rules.RESULT_COLUMNS`).
Each cell is the gymnast's routine on the column's apparatus, if the gymnast's
gender has one. The counting routines and subtotals use `rules.py`; organizers
see all routines, published or not.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from competition import rules
from competition.models import Competition, Gymnast, Routine, Team
from competition.rules import RESULT_COLUMNS, Apparatus, Gender, ScoredRoutine


@dataclass
class Cell:
    gymnast: Gymnast
    apparatus: Apparatus | None  # None: no apparatus for this gender in this column
    routine: Routine | None = None
    rotation: int | None = None
    published: bool = False
    counting: bool = False
    visible: bool = True  # False: outside the selected rotation
    editable: bool = False
    error: str = ""
    values: dict[str, str] = field(default_factory=dict)  # D, E, ND as shown in the inputs
    saved: dict[str, str] = field(default_factory=dict)  # D, E, ND as stored (for "Esc")

    @property
    def id(self) -> str:
        return f"cell-{self.gymnast.pk}-{self.apparatus.value if self.apparatus else 'none'}"

    @property
    def total(self) -> str:
        return rules.format_score(self.routine.total) if self.routine else ""


@dataclass
class Row:
    gymnast: Gymnast
    cells: list[Cell]


@dataclass
class ColumnSummary:
    subtotal: str
    counts: list[str]  # e.g. ["w 2/3", "m 1/3"]


@dataclass
class TeamSheet:
    team: Team
    rows: list[Row]
    summaries: list[ColumnSummary]
    total: str


def _values(routine: Routine | None) -> dict[str, str]:
    if routine is None:
        return {"d": "", "e": "", "nd": ""}
    return {
        "d": rules.format_score(routine.difficulty),
        "e": rules.format_score(routine.execution),
        "nd": rules.format_score(routine.neutral),
    }


def make_cell(
    competition: Competition,
    gymnast: Gymnast,
    apparatus: Apparatus | None,
    routine: Routine | None,
    counting: set,
    rotation_filter: int | None = None,
) -> Cell:
    cell = Cell(gymnast=gymnast, apparatus=apparatus, routine=routine)
    if apparatus is None:
        return cell
    status = competition.status
    cell.rotation = rules.rotation_of_routine(gymnast.team.group, apparatus)
    cell.published = cell.rotation <= status.latest_published_rotation
    cell.counting = routine is not None and routine.pk in counting
    cell.visible = rotation_filter is None or cell.rotation == rotation_filter
    cell.editable = competition.state == rules.CompetitionState.RUNNING and cell.visible
    cell.values = cell.saved = _values(routine)
    return cell


def counting_ids(routines: list[Routine]) -> set:
    return rules.counting_routines(
        ScoredRoutine(r.pk, r.gymnast.team_id, Apparatus(r.apparatus), r.total) for r in routines
    )


def team_sheets(
    competition: Competition, rotation_filter: int | None = None, columns: list[int] | None = None
) -> list[TeamSheet]:
    """All teams of the competition, ordered by group and name."""
    columns = list(range(len(RESULT_COLUMNS))) if columns is None else columns
    teams = list(competition.teams.order_by("group", "name").prefetch_related("gymnasts"))
    routines = list(
        Routine.objects.filter(gymnast__team__competition=competition).select_related("gymnast__team")
    )
    counting = counting_ids(routines)
    by_cell = {(r.gymnast_id, r.apparatus): r for r in routines}

    sheets = []
    for team in teams:
        gymnasts = sorted(team.gymnasts.all(), key=lambda g: (g.gender != Gender.WOMEN, g.name))
        rows = []
        for gymnast in gymnasts:
            gymnast.team = team  # avoid a query per cell
            cells = []
            for column in columns:
                apparatus = rules.column_apparatus(column, Gender(gymnast.gender))
                routine = by_cell.get((gymnast.pk, apparatus.value)) if apparatus else None
                cells.append(make_cell(competition, gymnast, apparatus, routine, counting, rotation_filter))
            rows.append(Row(gymnast, cells))

        team_routines = [r for r in routines if r.gymnast.team_id == team.pk]
        summaries = []
        for column in columns:
            apparatus_group = RESULT_COLUMNS[column][1]
            in_column = [r for r in team_routines if Apparatus(r.apparatus) in apparatus_group]
            subtotal = sum(r.total for r in in_column if r.pk in counting)
            counts = []
            for apparatus in apparatus_group:
                number = sum(1 for r in in_column if r.apparatus == apparatus.value)
                prefix = ("w " if apparatus.gender == Gender.WOMEN else "m ") if len(apparatus_group) > 1 else ""
                counts.append(f"{prefix}{number}/{rules.MAX_ROUTINES_PER_TEAM_APPARATUS}")
            summaries.append(ColumnSummary(rules.format_score(subtotal), counts))
        total = sum(r.total for r in team_routines if r.pk in counting)
        sheets.append(TeamSheet(team, rows, summaries, rules.format_score(total)))
    return sheets
