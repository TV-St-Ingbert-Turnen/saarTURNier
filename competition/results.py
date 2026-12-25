"""Results (spec §9.2, §9.5): the team ranking, the individual results and the best per apparatus.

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
from competition.rules import APPARATUS_PAIRS, GENDER_LABELS, GENDER_ORDER, PAIR_NUMBERS, Apparatus, ScoredRoutine

# URL values of the apparatus filter, one per apparatus pair, e.g. "boden", "stufenbarren-reck".
PAIR_SLUGS = {slugify(pair.label): number for number, pair in APPARATUS_PAIRS.items()}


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
            c.pk, c.name, str(c.date), c.state, c.ended_rotations, c.final_published, c.num_groups,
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
    """The published routines (§9.1): those of rotations that have ended; the last one only
    once the final results are published."""
    return load_up_to(competition, competition.status.latest_published_rotation)


def load_entered(competition: Competition) -> Published:
    """All routines entered so far, including the active rotation (organizers only)."""
    status = competition.status
    return load_up_to(competition, competition.status.latest_performed_rotation)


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


def scored(routines: list[Routine]) -> list[ScoredRoutine]:
    """The routines as `rules.py` sees them. Keep them in entry order: among scores equal in
    Total, E and D, the routine entered first counts (§8)."""
    return [
        ScoredRoutine(r.pk, r.gymnast.team_id, Apparatus(r.apparatus), r.total, r.execution, r.difficulty)
        for r in routines
    ]


def selected_rotation(value: str, latest: int) -> tuple[int, str]:
    """The rotation selector (§9.2): default and maximum is the latest rotation shown.
    Returns the rotation and the URL value ("" while following the latest one)."""
    if value.isdigit() and 1 <= int(value) < latest:
        return int(value), value
    return latest, ""


# --- Team ranking ---------------------------------------------------------------


NOT_YET = "–"  # an apparatus pair the team has not performed on up to the selected rotation


def pair_total(team: Team, pair: int, total: int, rotation: int) -> str:
    """A team's subtotal on an apparatus pair, or "–" if its turn there comes later. A pair the
    team has performed on without counting scores shows 0.00."""
    if rules.rotation_for(team.group, pair) > rotation:
        return NOT_YET
    return rules.format_score(total)


@dataclass
class RankingRow:
    rank: int
    team: Team
    pair_totals: list[str]  # in pair order 1-4
    total: str

    @property
    def pairs(self) -> list[tuple[str, str]]:
        """(pair label, subtotal), for the one-line summary on phones."""
        return [(APPARATUS_PAIRS[pair].label, total) for pair, total in zip(PAIR_NUMBERS, self.pair_totals)]


def ranking(published: Published, rotation: int) -> list[RankingRow]:
    teams = {team.pk: team for team in published.teams}
    standings = rules.standings(list(teams), scored(published.up_to(rotation)))
    return [
        RankingRow(
            rank=standing.rank,
            team=teams[standing.team],
            pair_totals=[
                pair_total(teams[standing.team], pair, standing.pair_totals[pair], rotation) for pair in PAIR_NUMBERS
            ],
            total=rules.format_score(standing.total),
        )
        for standing in standings
    ]


# --- Individual results ---------------------------------------------------------


@dataclass
class ResultCell:
    apparatus: Apparatus
    routine: Routine | None = None
    counting: bool = False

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


def _pair_classes(pairs: set[int]) -> str:
    return " ".join(f"has-p{pair}" for pair in sorted(pairs))


@dataclass
class ResultRow:
    gymnast: Gymnast
    cells: list[ResultCell]

    @property
    def pairs(self) -> set[int]:
        """The apparatus pairs on which the gymnast has a routine."""
        return {cell.apparatus.pair for cell in self.cells if cell.routine}

    @property
    def pair_classes(self) -> str:
        """CSS classes; on phones, rows without a routine on the shown pair are hidden."""
        return _pair_classes(self.pairs)


@dataclass
class ResultSection:
    """The women or the men of a team, under a header naming their apparatus of each shown pair."""

    label: str  # "weiblich" / "männlich"
    apparatus: list[Apparatus]  # per shown column
    rows: list[ResultRow]

    @property
    def pair_classes(self) -> str:
        return _pair_classes(set().union(*(row.pairs for row in self.rows)))


@dataclass
class PendingPair:
    """An apparatus pair the team has not performed on up to the selected rotation."""

    pair: int
    label: str
    rotation: int  # when the team performs there


@dataclass
class TeamResult:
    rank: int
    team: Team
    total: str
    column_totals: list[tuple[int, str]]  # per shown column: (apparatus pair, its subtotal or "–")
    sections: list[ResultSection]
    pending: list[PendingPair]  # shown pairs the team has not reached yet

    @property
    def pending_classes(self) -> str:
        return " ".join(f"todo-p{item.pair}" for item in self.pending)

    @property
    def done_pairs(self) -> list[tuple[int, str]]:
        """Shown pairs the team has performed on: on phones, a pending pair points to these (§9.2)."""
        waiting = {item.pair for item in self.pending}
        return [(pair, APPARATUS_PAIRS[pair].label) for pair, _ in self.column_totals if pair not in waiting]


def individual_results(published: Published, rotation: int, pairs: list[int]) -> list[TeamResult]:
    """One entry per team, ordered by rank. Each column is an apparatus pair (all of them unless
    the apparatus filter is used); the women's section comes first, then the men's. With a
    single pair, only gymnasts with a routine on it are listed (§9.2)."""
    routines = published.up_to(rotation)
    scored_routines = scored(routines)
    counting = rules.counting_routines(scored_routines)
    by_cell = {(r.gymnast_id, r.apparatus): r for r in routines}
    teams = {team.pk: team for team in published.teams}

    results = []
    for standing in rules.standings(list(teams), scored_routines):
        team = teams[standing.team]
        sections = []
        for gender in GENDER_ORDER:
            apparatus = [APPARATUS_PAIRS[pair].for_gender(gender) for pair in pairs]
            rows = []
            for gymnast in sorted((g for g in team.gymnasts.all() if g.gender == gender), key=lambda g: g.name):
                cells = []
                for item in apparatus:
                    routine = by_cell.get((gymnast.pk, item.value))
                    cells.append(
                        ResultCell(
                            apparatus=item,
                            routine=routine,
                            counting=routine is not None and routine.pk in counting,
                        )
                    )
                row = ResultRow(gymnast, cells)
                if len(pairs) > 1 or row.pairs:
                    rows.append(row)
            if rows:
                sections.append(ResultSection(GENDER_LABELS[gender], apparatus, rows))
        results.append(
            TeamResult(
                rank=standing.rank,
                team=team,
                total=rules.format_score(standing.total),
                column_totals=[(pair, pair_total(team, pair, standing.pair_totals[pair], rotation)) for pair in pairs],
                sections=sections,
                pending=[
                    PendingPair(pair, APPARATUS_PAIRS[pair].label, rules.rotation_for(team.group, pair))
                    for pair in pairs
                    if rules.rotation_for(team.group, pair) > rotation
                ],
            )
        )
    return results


# --- Best per apparatus -----------------------------------------------------------


@dataclass
class BestEntry:
    place: int
    routine: Routine
    team: Team

    @property
    def cell(self) -> ResultCell:
        return ResultCell(Apparatus(self.routine.apparatus), self.routine)


@dataclass
class BestApparatus:
    apparatus: Apparatus
    entries: list[BestEntry]


def best_per_apparatus(published: Published) -> list[BestApparatus]:
    """The top 3 of each apparatus over all loaded routines (§9.5), women's apparatus first."""
    routines = {r.pk: r for r in published.routines}
    teams = {team.pk: team for team in published.teams}
    return [
        BestApparatus(
            apparatus,
            [
                BestEntry(p.place, routines[p.routine.routine], teams[p.routine.team])
                for p in placings
            ],
        )
        for apparatus, placings in rules.best_per_apparatus(scored(published.routines)).items()
    ]
