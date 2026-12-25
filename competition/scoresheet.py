"""The organizer's score sheet: one table per team, like the public results (spec §9.2), but editable.

Each column is an apparatus pair. The women come first, under a header naming the
women's apparatus, then the men under the men's apparatus; each cell is the gymnast's
routine on that apparatus. The counting routines and subtotals use `rules.py`;
organizers see all routines, published or not.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from competition import results, rules
from competition.models import Competition, Gymnast, Routine, Team
from competition.rules import APPARATUS_PAIRS, GENDER_LABELS, GENDER_ORDER, PAIR_NUMBERS, Apparatus


@dataclass
class Cell:
    gymnast: Gymnast
    apparatus: Apparatus
    routine: Routine | None = None
    rotation: int | None = None
    published: bool = False
    future: bool = False  # its rotation has not started yet
    counting: bool = False
    visible: bool = True  # False: outside the selected rotation
    editable: bool = False
    error: str = ""
    values: dict[str, str] = field(default_factory=dict)  # D, E, ND as shown in the inputs
    saved: dict[str, str] = field(default_factory=dict)  # D, E, ND as stored (for "Esc")

    @property
    def id(self) -> str:
        return f"cell-{self.gymnast.pk}-{self.apparatus.value}"

    @property
    def total(self) -> str:
        return rules.format_score(self.routine.total) if self.routine else ""


@dataclass
class Row:
    gymnast: Gymnast
    cells: list[Cell]


@dataclass
class SheetSection:
    """The women or the men of a team, under a header naming their apparatus of each shown pair."""

    label: str  # "weiblich" / "männlich"
    # per shown column: apparatus, its routine count (e.g. "2/3") and the team's rotation on it
    headers: list[tuple[Apparatus, str, int]]
    rows: list[Row]


@dataclass
class TeamSheet:
    team: Team
    sections: list[SheetSection]
    pair_totals: list[str]  # per shown column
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
    apparatus: Apparatus,
    routine: Routine | None,
    counting: set,
    rotation_filter: int | None = None,
) -> Cell:
    cell = Cell(gymnast=gymnast, apparatus=apparatus, routine=routine)
    status = competition.status
    cell.rotation = rules.rotation_of_routine(gymnast.team.group, apparatus)
    cell.published = cell.rotation <= status.latest_published_rotation
    cell.future = cell.rotation > (status.active_rotation or status.latest_published_rotation)
    cell.counting = routine is not None and routine.pk in counting
    cell.visible = rotation_filter is None or cell.rotation == rotation_filter
    cell.editable = competition.state == rules.CompetitionState.RUNNING and cell.visible
    cell.values = cell.saved = _values(routine)
    return cell


def counting_ids(routines: list[Routine]) -> set:
    return rules.counting_routines(results.scored(routines))


def team_sheets(
    competition: Competition, rotation_filter: int | None = None, pairs: list[int] | None = None
) -> list[TeamSheet]:
    """All teams of the competition, ordered by group and name; one column per apparatus pair."""
    pairs = list(PAIR_NUMBERS) if pairs is None else pairs
    teams = list(competition.teams.order_by("group", "name").prefetch_related("gymnasts"))
    routines = list(
        Routine.objects.filter(gymnast__team__competition=competition).select_related("gymnast__team")
    )
    counting = counting_ids(routines)
    status = competition.status
    reached = status.active_rotation or status.latest_published_rotation  # rotations performed so far
    by_cell = {(r.gymnast_id, r.apparatus): r for r in routines}

    sheets = []
    for team in teams:
        team_routines = [r for r in routines if r.gymnast.team_id == team.pk]
        sections = []
        for gender in GENDER_ORDER:
            gymnasts = sorted((g for g in team.gymnasts.all() if g.gender == gender), key=lambda g: g.name)
            if not gymnasts:
                continue
            apparatus = [APPARATUS_PAIRS[pair].for_gender(gender) for pair in pairs]
            headers = [
                (
                    item,
                    f"{sum(1 for r in team_routines if r.apparatus == item.value)}/{rules.MAX_ROUTINES_PER_TEAM_APPARATUS}",
                    rules.rotation_for(team.group, item.pair),
                )
                for item in apparatus
            ]
            rows = []
            for gymnast in gymnasts:
                gymnast.team = team  # avoid a query per cell
                cells = [
                    make_cell(competition, gymnast, item, by_cell.get((gymnast.pk, item.value)), counting, rotation_filter)
                    for item in apparatus
                ]
                rows.append(Row(gymnast, cells))
            sections.append(SheetSection(GENDER_LABELS[gender], headers, rows))

        pair_totals = []
        for pair in pairs:
            on_pair = [r for r in team_routines if Apparatus(r.apparatus).pair == pair]
            if not on_pair and rules.rotation_for(team.group, pair) > reached:
                pair_totals.append("–")  # the team's turn on this pair is still to come
            else:
                pair_totals.append(rules.format_score(sum(r.total for r in on_pair if r.pk in counting)))
        total = sum(r.total for r in team_routines if r.pk in counting)
        sheets.append(TeamSheet(team, sections, pair_totals, rules.format_score(total)))
    return sheets
