"""Competition rules of saarTURNier, as plain Python.

This module has no Django or database access. Models, views and services call
into it, so that every rule lives in exactly one place and can be tested in
isolation. Section references (§) point to docs/spec.md.

Conventions:
- Rotations and rotation groups are numbered from 1.
- Apparatus pairs are numbered 1 to 4 in the order of §3.1.
- Scores are integers in thousandths (8.75 points -> 8750), never floats.
- Rule violations raise RuleViolation with a German message for the UI.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from itertools import product


class RuleViolation(Exception):
    """An action would break a competition rule. The message is shown to users."""


# ---------------------------------------------------------------------------
# Apparatus and apparatus pairs (§3.1)
# ---------------------------------------------------------------------------


class Gender(StrEnum):
    WOMEN = "W"
    MEN = "M"


GENDER_LABELS = {Gender.WOMEN: "weiblich", Gender.MEN: "männlich"}
# Order of the women's and men's sections in the individual results (§9.2).
GENDER_ORDER: tuple[Gender, ...] = (Gender.WOMEN, Gender.MEN)


class Apparatus(StrEnum):
    """The 8 gender-specific apparatus."""

    FLOOR_WOMEN = "FX_W"
    VAULT_WOMEN = "VT_W"
    UNEVEN_BARS = "UB"
    BALANCE_BEAM = "BB"
    FLOOR_MEN = "FX_M"
    VAULT_MEN = "VT_M"
    HORIZONTAL_BAR = "HB"
    PARALLEL_BARS = "PB"

    @property
    def gender(self) -> Gender:
        return _APPARATUS_INFO[self][0]

    @property
    def pair(self) -> int:
        return _APPARATUS_INFO[self][1]

    @property
    def label(self) -> str:
        return _APPARATUS_INFO[self][2]

    @property
    def short_label(self) -> str:
        """The label without the gender, e.g. "Boden", for tables already split by gender."""
        return self.label.split(" (")[0]


_APPARATUS_INFO: dict[Apparatus, tuple[Gender, int, str]] = {
    Apparatus.FLOOR_WOMEN: (Gender.WOMEN, 1, "Boden (weiblich)"),
    Apparatus.FLOOR_MEN: (Gender.MEN, 1, "Boden (männlich)"),
    Apparatus.VAULT_WOMEN: (Gender.WOMEN, 2, "Sprung (weiblich)"),
    Apparatus.VAULT_MEN: (Gender.MEN, 2, "Sprung (männlich)"),
    Apparatus.UNEVEN_BARS: (Gender.WOMEN, 3, "Stufenbarren"),
    Apparatus.HORIZONTAL_BAR: (Gender.MEN, 3, "Reck"),
    Apparatus.BALANCE_BEAM: (Gender.WOMEN, 4, "Schwebebalken"),
    Apparatus.PARALLEL_BARS: (Gender.MEN, 4, "Barren"),
}


@dataclass(frozen=True)
class ApparatusPair:
    number: int
    label: str
    women: Apparatus
    men: Apparatus

    @property
    def apparatus(self) -> tuple[Apparatus, Apparatus]:
        return (self.women, self.men)

    def for_gender(self, gender: Gender) -> Apparatus:
        return self.women if gender == Gender.WOMEN else self.men


APPARATUS_PAIRS: dict[int, ApparatusPair] = {
    1: ApparatusPair(1, "Boden", Apparatus.FLOOR_WOMEN, Apparatus.FLOOR_MEN),
    2: ApparatusPair(2, "Sprung", Apparatus.VAULT_WOMEN, Apparatus.VAULT_MEN),
    3: ApparatusPair(3, "Stufenbarren / Reck", Apparatus.UNEVEN_BARS, Apparatus.HORIZONTAL_BAR),
    4: ApparatusPair(4, "Schwebebalken / Barren", Apparatus.BALANCE_BEAM, Apparatus.PARALLEL_BARS),
}

PAIR_NUMBERS: tuple[int, ...] = tuple(APPARATUS_PAIRS)
NUM_ROTATIONS = 4
MIN_GROUPS = 1
MAX_GROUPS = 4


# ---------------------------------------------------------------------------
# Rotation groups and schedule (§3.2)
# ---------------------------------------------------------------------------


def check_num_groups(num_groups: int) -> None:
    if not MIN_GROUPS <= num_groups <= MAX_GROUPS:
        raise RuleViolation(f"Es sind {MIN_GROUPS} bis {MAX_GROUPS} Riegen erlaubt.")


def _check_rotation(rotation: int) -> None:
    if not 1 <= rotation <= NUM_ROTATIONS:
        raise RuleViolation(f"Durchgang {rotation} gibt es nicht (1 bis {NUM_ROTATIONS}).")


def pair_for_group(group: int, rotation: int) -> int:
    """Apparatus pair of a group in a rotation: group g starts on pair g and moves on by one."""
    _check_rotation(rotation)
    return (group - 1 + rotation - 1) % len(PAIR_NUMBERS) + 1


def rotation_for(group: int, pair: int) -> int:
    """The rotation in which a group performs on an apparatus pair."""
    return (pair - group) % len(PAIR_NUMBERS) + 1


def group_on_pair(num_groups: int, rotation: int, pair: int) -> int | None:
    """The group on an apparatus pair in a rotation, or None if the pair is idle."""
    check_num_groups(num_groups)
    for group in range(1, num_groups + 1):
        if pair_for_group(group, rotation) == pair:
            return group
    return None


def pairs_in_use(num_groups: int, rotation: int) -> frozenset[int]:
    check_num_groups(num_groups)
    return frozenset(pair_for_group(group, rotation) for group in range(1, num_groups + 1))


def apparatus_in_use(num_groups: int, rotation: int) -> frozenset[Apparatus]:
    return frozenset(
        apparatus
        for pair in pairs_in_use(num_groups, rotation)
        for apparatus in APPARATUS_PAIRS[pair].apparatus
    )


def rotation_of_routine(team_group: int, apparatus: Apparatus) -> int:
    """A routine's rotation follows from the team's group and the apparatus (§4.3)."""
    return rotation_for(team_group, apparatus.pair)


# ---------------------------------------------------------------------------
# Distribution of teams to rotation groups (§3.2)
# ---------------------------------------------------------------------------


def distribute_teams[T](teams: Sequence[T], num_groups: int) -> dict[int, list[T]]:
    """Distribute teams so that group sizes differ by at most one (round robin)."""
    check_num_groups(num_groups)
    groups: dict[int, list[T]] = {group: [] for group in range(1, num_groups + 1)}
    for index, team in enumerate(teams):
        groups[index % num_groups + 1].append(team)
    return groups


def group_for_new_team(group_sizes: Mapping[int, int], num_groups: int) -> int:
    """The group for a team added later: the smallest group (the lowest number on ties)."""
    check_num_groups(num_groups)
    return min(range(1, num_groups + 1), key=lambda group: (group_sizes.get(group, 0), group))


def groups_balanced(group_sizes: Mapping[int, int], num_groups: int) -> bool:
    """True if all groups exist and their team counts differ by at most one."""
    sizes = [group_sizes.get(group, 0) for group in range(1, num_groups + 1)]
    return max(sizes) - min(sizes) <= 1


# ---------------------------------------------------------------------------
# Judges panel pairs (§2.2)
# ---------------------------------------------------------------------------


def concurrent_pairs(num_groups: int) -> frozenset[frozenset[int]]:
    """All combinations of two apparatus pairs that are in use in the same rotation."""
    result: set[frozenset[int]] = set()
    for rotation in range(1, NUM_ROTATIONS + 1):
        in_use = sorted(pairs_in_use(num_groups, rotation))
        for i, first in enumerate(in_use):
            for second in in_use[i + 1 :]:
                result.add(frozenset((first, second)))
    return frozenset(result)


def validate_panel_pair_assignment(
    num_groups: int, assignment: Mapping[int, Hashable]
) -> list[str]:
    """Check an assignment {apparatus pair: judges panel pair}. Returns problems (empty if valid).

    Every apparatus pair is in use in some rotation, so every pair needs a judges
    panel pair. One judges panel pair may cover several apparatus pairs only if
    they are never in use in the same rotation.
    """
    check_num_groups(num_groups)
    problems: list[str] = []
    for pair in PAIR_NUMBERS:
        if assignment.get(pair) is None:
            problems.append(f"Gerätepaar {APPARATUS_PAIRS[pair].label} hat kein Kampfrichterpaar.")
    for key in assignment:
        if key not in APPARATUS_PAIRS:
            problems.append(f"Gerätepaar {key} gibt es nicht.")
    for combination in sorted(concurrent_pairs(num_groups), key=sorted):
        first, second = sorted(combination)
        panel_pair = assignment.get(first)
        if panel_pair is not None and panel_pair == assignment.get(second):
            problems.append(
                f"Ein Kampfrichterpaar kann nicht {APPARATUS_PAIRS[first].label} und "
                f"{APPARATUS_PAIRS[second].label} werten, weil beide im selben Durchgang belegt sind."
            )
    return problems


def panel_pair_route(
    num_groups: int, assignment: Mapping[int, Hashable], panel_pair: Hashable
) -> dict[int, int | None]:
    """For each rotation, the apparatus pair a judges panel pair judges (None: nothing to judge)."""
    route: dict[int, int | None] = {}
    for rotation in range(1, NUM_ROTATIONS + 1):
        covered = [
            pair
            for pair in pairs_in_use(num_groups, rotation)
            if assignment.get(pair) == panel_pair
        ]
        route[rotation] = covered[0] if covered else None
    return route


def default_panel_pair_assignment(num_groups: int) -> dict[int, int]:
    """{apparatus pair: judges panel pair number}, using the minimum number of pairs (§2.2).

    Each apparatus pair gets the lowest pair number not used by an apparatus pair
    that is in use in the same rotation. 4 groups: 1-2-3-4; 3 groups: 1-2-3-4;
    2 groups: 1-2-1-2; 1 group: 1-1-1-1.
    """
    conflicts = concurrent_pairs(num_groups)
    assignment: dict[int, int] = {}
    for pair in PAIR_NUMBERS:
        taken = {number for other, number in assignment.items() if frozenset((other, pair)) in conflicts}
        assignment[pair] = min(n for n in range(1, len(PAIR_NUMBERS) + 1) if n not in taken)
    return assignment


def num_panel_pairs(num_groups: int) -> int:
    return max(default_panel_pair_assignment(num_groups).values())


def panel_pair_covers(num_groups: int, panel_pair: int) -> list[int]:
    """The apparatus pairs a judges panel pair covers."""
    return [
        pair for pair, number in default_panel_pair_assignment(num_groups).items() if number == panel_pair
    ]


def panel_apparatus(num_groups: int, panel_pair: int, gender: Gender, rotation: int) -> Apparatus | None:
    """The apparatus a judges panel judges in a rotation, or None if it has nothing to judge."""
    pair = panel_pair_route(num_groups, default_panel_pair_assignment(num_groups), panel_pair)[rotation]
    if pair is None:
        return None
    pair_info = APPARATUS_PAIRS[pair]
    return pair_info.women if gender == Gender.WOMEN else pair_info.men


def _short_label(apparatus: Apparatus) -> str:
    return apparatus.label.split(" (")[0]


def panel_label(num_groups: int, panel_pair: int, gender: Gender) -> str:
    """A readable name for a judges panel, derived from what it covers (§2.2)."""
    gymnasts = GENDER_LABELS[gender]
    covers = panel_pair_covers(num_groups, panel_pair)
    apparatus = [
        APPARATUS_PAIRS[pair].women if gender == Gender.WOMEN else APPARATUS_PAIRS[pair].men
        for pair in covers
    ]
    if len(covers) == len(PAIR_NUMBERS):
        return f"Kampfgericht ({gymnasts})"
    if len(covers) == 1:
        return f"Kampfgericht {apparatus[0].label}"
    return f"Kampfgericht {panel_pair} ({gymnasts}): " + ", ".join(_short_label(a) for a in apparatus)


def min_panel_pairs(num_groups: int) -> int:
    """The smallest number of judges panel pairs that can cover a competition."""
    conflicts = concurrent_pairs(num_groups)
    for count in range(1, len(PAIR_NUMBERS) + 1):
        for colors in product(range(count), repeat=len(PAIR_NUMBERS)):
            assignment = dict(zip(PAIR_NUMBERS, colors, strict=True))
            if all(
                assignment[first] != assignment[second]
                for first, second in (sorted(c) for c in conflicts)
            ):
                return count
    return len(PAIR_NUMBERS)


# ---------------------------------------------------------------------------
# Routines (§4)
# ---------------------------------------------------------------------------

MAX_ROUTINES_PER_TEAM_APPARATUS = 3


def check_routine_allowed(
    apparatus: Apparatus,
    gymnast: Hashable,
    gymnast_gender: Gender,
    existing_gymnasts: Sequence[Hashable],
) -> None:
    """Check whether a routine may be added for a gymnast on an apparatus.

    `existing_gymnasts` are the gymnasts of the team's existing routines on this
    apparatus. When a routine is edited, leave that routine out of the list.
    """
    if gymnast_gender != apparatus.gender:
        raise RuleViolation(f"{apparatus.label} ist nur für Geschlecht „{GENDER_LABELS[apparatus.gender]}“.")
    if gymnast in existing_gymnasts:
        raise RuleViolation(f"Diese Person hat an {apparatus.label} bereits eine Übung.")
    if len(existing_gymnasts) >= MAX_ROUTINES_PER_TEAM_APPARATUS:
        raise RuleViolation(
            f"Die Mannschaft hat an {apparatus.label} bereits "
            f"{MAX_ROUTINES_PER_TEAM_APPARATUS} Übungen."
        )


def check_gymnast_deletable(has_routines: bool) -> None:
    """A gymnast with routines can be renamed but not deleted (§4.1)."""
    if has_routines:
        raise RuleViolation("Turner/innen mit Übungen können umbenannt, aber nicht gelöscht werden.")


# ---------------------------------------------------------------------------
# Scores (§5)
# ---------------------------------------------------------------------------

SCORE_SCALE = 1000  # stored unit: thousandths of a point
SCORE_DECIMALS = 2  # allowed input precision (§5.1; 3 may be decided later)
MAX_EXECUTION = 10 * SCORE_SCALE


class ScoreField(StrEnum):
    DIFFICULTY = "D"
    EXECUTION = "E"
    NEUTRAL = "ND"


def parse_score(text: str, score_field: ScoreField) -> int:
    """Parse a score input such as "8.75" or "8,75" into thousandths."""
    cleaned = text.strip().replace(",", ".")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise RuleViolation(f"{score_field}: '{text}' ist keine Zahl.") from None
    if not value.is_finite():
        raise RuleViolation(f"{score_field}: '{text}' ist keine Zahl.")
    if value != value.quantize(Decimal(1).scaleb(-SCORE_DECIMALS)):
        raise RuleViolation(f"{score_field}: höchstens {SCORE_DECIMALS} Nachkommastellen.")
    return int(value * SCORE_SCALE)


NO_SCORE_ENTERED = "Bitte mindestens einen Wert eingeben (D, E oder ND)."


def parse_routine_scores(d_text: str, e_text: str, nd_text: str) -> tuple[int, int, int]:
    """Parse the three inputs of a routine (§5.1). An empty input counts as 0, since D, E and
    neutral deductions may all be 0; but at least one of them must be entered."""
    texts = [str(text or "").strip() for text in (d_text, e_text, nd_text)]
    if not any(texts):
        raise RuleViolation(NO_SCORE_ENTERED)
    fields = (ScoreField.DIFFICULTY, ScoreField.EXECUTION, ScoreField.NEUTRAL)
    d, e, nd = (parse_score(text, field) if text else 0 for text, field in zip(texts, fields))
    return d, e, nd


# Also the messages of the routine model's database constraints, which check the same ranges.
DIFFICULTY_NEGATIVE = "D darf nicht negativ sein."
EXECUTION_OUT_OF_RANGE = "E muss zwischen 0 und 10 liegen."
NEUTRAL_NEGATIVE = "Neutrale Abzüge dürfen nicht negativ sein."


def check_scores(difficulty: int, execution: int, neutral: int) -> None:
    if difficulty < 0:
        raise RuleViolation(DIFFICULTY_NEGATIVE)
    if not 0 <= execution <= MAX_EXECUTION:
        raise RuleViolation(EXECUTION_OUT_OF_RANGE)
    if neutral < 0:
        raise RuleViolation(NEUTRAL_NEGATIVE)


def routine_total(difficulty: int, execution: int, neutral: int) -> int:
    """Total = D + E − neutral deductions; a total below 0 counts as 0 (§5)."""
    check_scores(difficulty, execution, neutral)
    return max(0, difficulty + execution - neutral)


def format_score(value: int, decimals: int = 2) -> str:
    """Format thousandths for display, e.g. 11800 -> "11.80"."""
    quantum = Decimal(1).scaleb(-decimals)
    return str((Decimal(value) / SCORE_SCALE).quantize(quantum, rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------------------
# Competition, rotation and apparatus states (§6, §7)
# ---------------------------------------------------------------------------


class CompetitionState(StrEnum):
    SETUP = "SETUP"
    RUNNING = "RUNNING"
    ARCHIVED = "ARCHIVED"


class RotationState(StrEnum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"


class ApparatusState(StrEnum):
    INACTIVE = "INACTIVE"
    OPEN = "OPEN"
    COMPLETED = "COMPLETED"


@dataclass(frozen=True)
class CompetitionStatus:
    """The stored state of a competition, from which all other states are derived.

    Only four things are stored: the competition state, how many rotations have
    been ended, which apparatus of the active rotation are completed, and whether the
    final results (rotation 4) are published (§9.1).
    Rotation states, apparatus states and pair states are derived (§6.3, §7).
    Transitions return a new CompetitionStatus and raise RuleViolation if not allowed.
    """

    num_groups: int
    state: CompetitionState = CompetitionState.SETUP
    ended_rotations: int = 0
    completed_apparatus: frozenset[Apparatus] = frozenset()
    final_published: bool = False

    def __post_init__(self) -> None:
        check_num_groups(self.num_groups)
        if not 0 <= self.ended_rotations <= NUM_ROTATIONS:
            raise ValueError("ended_rotations out of range")
        if self.final_published and self.ended_rotations < NUM_ROTATIONS:
            raise ValueError("final results published before the last rotation ended")

    # Derived states -------------------------------------------------------

    def rotation_state(self, rotation: int) -> RotationState:
        _check_rotation(rotation)
        if self.state == CompetitionState.SETUP:
            return RotationState.PENDING
        if rotation <= self.ended_rotations:
            return RotationState.COMPLETED
        if rotation == self.ended_rotations + 1:
            return RotationState.ACTIVE
        return RotationState.PENDING

    @property
    def active_rotation(self) -> int | None:
        if self.state != CompetitionState.RUNNING or self.ended_rotations >= NUM_ROTATIONS:
            return None
        return self.ended_rotations + 1

    @property
    def latest_published_rotation(self) -> int:
        """0 if nothing is published yet. Rotations 1-3 are published when they end; the last
        one only with the final results, e.g. at the award ceremony (§9.1)."""
        if self.ended_rotations == NUM_ROTATIONS and not self.final_published:
            return NUM_ROTATIONS - 1
        return self.ended_rotations

    @property
    def latest_performed_rotation(self) -> int:
        """The rotations whose scores have been entered so far: the active one, or the last ended."""
        return self.active_rotation or self.ended_rotations

    @property
    def awaiting_final_publication(self) -> bool:
        """All rotations have ended, but the final results are not public yet (§9.1)."""
        return self.state == CompetitionState.RUNNING and self.ended_rotations == NUM_ROTATIONS and not self.final_published

    def apparatus_state(self, rotation: int, apparatus: Apparatus) -> ApparatusState | None:
        """State of an apparatus in a rotation, or None if it is idle there (§6.1)."""
        if apparatus not in apparatus_in_use(self.num_groups, rotation):
            return None
        rotation_state = self.rotation_state(rotation)
        if rotation_state == RotationState.PENDING:
            return ApparatusState.INACTIVE
        if rotation_state == RotationState.COMPLETED:
            return ApparatusState.COMPLETED
        if apparatus in self.completed_apparatus:
            return ApparatusState.COMPLETED
        return ApparatusState.OPEN

    def pair_completed(self, rotation: int, pair: int) -> bool:
        return all(
            self.apparatus_state(rotation, apparatus) == ApparatusState.COMPLETED
            for apparatus in APPARATUS_PAIRS[pair].apparatus
        )

    @property
    def ready_to_end(self) -> bool:
        """All apparatus pairs in use in the active rotation are completed (§7.6)."""
        rotation = self.active_rotation
        if rotation is None:
            return False
        return all(
            self.pair_completed(rotation, pair) for pair in pairs_in_use(self.num_groups, rotation)
        )

    def judges_may_edit(self, apparatus: Apparatus) -> bool:
        """Judges may enter, edit and delete only on an OPEN apparatus of the active rotation."""
        rotation = self.active_rotation
        return (
            rotation is not None
            and self.apparatus_state(rotation, apparatus) == ApparatusState.OPEN
        )

    @property
    def setup_editable(self) -> bool:
        """Teams, groups and panel assignments can only be changed during setup (§7.1)."""
        return self.state == CompetitionState.SETUP

    # Transitions ----------------------------------------------------------

    def start(self, setup_problems: Sequence[str]) -> CompetitionStatus:
        """Start the competition (organizer action). Starts rotation 1 (§7.1, §7.5).

        `setup_problems` comes from `check_ready_to_start`; it must be empty.
        """
        if self.state != CompetitionState.SETUP:
            raise RuleViolation("Der Wettkampf wurde bereits gestartet.")
        if setup_problems:
            raise RuleViolation("Der Wettkampf kann noch nicht starten: " + " ".join(setup_problems))
        return replace(self, state=CompetitionState.RUNNING)

    def complete_apparatus(self, apparatus: Apparatus) -> CompetitionStatus:
        """The judges panel, or an organizer in its place, marks the apparatus as completed (§6.1)."""
        rotation = self._require_active_rotation()
        state = self.apparatus_state(rotation, apparatus)
        if state is None:
            raise RuleViolation(f"{apparatus.label} ist in diesem Durchgang nicht belegt.")
        if state != ApparatusState.OPEN:
            raise RuleViolation(f"{apparatus.label} ist bereits abgeschlossen.")
        return replace(self, completed_apparatus=self.completed_apparatus | {apparatus})

    def reopen_apparatus(self, apparatus: Apparatus) -> CompetitionStatus:
        """An organizer reopens one apparatus while its rotation is ACTIVE (§6.2)."""
        rotation = self._require_active_rotation()
        if self.apparatus_state(rotation, apparatus) != ApparatusState.COMPLETED:
            raise RuleViolation(f"{apparatus.label} ist nicht abgeschlossen.")
        return replace(self, completed_apparatus=self.completed_apparatus - {apparatus})

    def end_rotation(self) -> CompetitionStatus:
        """End the active rotation (organizer action): publish it and start the next (§7.6).
        The last rotation is not published yet: see `publish_final`."""
        self._require_active_rotation()
        if not self.ready_to_end:
            raise RuleViolation("Der Durchgang kann erst beendet werden, wenn alle Geräte abgeschlossen sind.")
        return replace(self, ended_rotations=self.ended_rotations + 1, completed_apparatus=frozenset())

    def publish_final(self) -> CompetitionStatus:
        """Publish the final results (organizer action): the last rotation and the best per
        apparatus (§9.1, §9.5)."""
        if self.state != CompetitionState.RUNNING or self.ended_rotations < NUM_ROTATIONS:
            raise RuleViolation("Das Endergebnis kann erst nach dem letzten Durchgang veröffentlicht werden.")
        if self.final_published:
            raise RuleViolation("Das Endergebnis ist bereits veröffentlicht.")
        return replace(self, final_published=True)

    def close(self) -> CompetitionStatus:
        """Close the competition once the final results are published (§7.1)."""
        if self.state != CompetitionState.RUNNING or self.ended_rotations < NUM_ROTATIONS:
            raise RuleViolation("Der Wettkampf kann erst nach dem letzten Durchgang abgeschlossen werden.")
        if not self.final_published:
            raise RuleViolation("Der Wettkampf kann erst abgeschlossen werden, wenn das Endergebnis veröffentlicht ist.")
        return replace(self, state=CompetitionState.ARCHIVED)

    def _require_active_rotation(self) -> int:
        rotation = self.active_rotation
        if rotation is None:
            raise RuleViolation("Es läuft gerade kein Durchgang.")
        return rotation


def check_ready_to_start(
    num_groups: int,
    team_groups: Mapping[Hashable, int | None],
    judges_per_panel: Mapping[str, int],
) -> list[str]:
    """Problems that prevent starting the competition (§7.1). Empty if ready.

    `judges_per_panel` maps each judges panel's label to its number of judges.
    The judges panels themselves are created and assigned by the system (§2.2).
    """
    check_num_groups(num_groups)
    problems: list[str] = []
    if not team_groups:
        problems.append("Es gibt noch keine Mannschaften.")
    if any(group is None or not 1 <= group <= num_groups for group in team_groups.values()):
        problems.append("Nicht alle Mannschaften sind einer Riege zugeordnet.")
    if len(judges_per_panel) != 2 * num_panel_pairs(num_groups):
        problems.append("Die Kampfgerichte passen nicht zur Anzahl der Riegen.")
    for label, count in judges_per_panel.items():
        if count < 1:
            problems.append(f"{label}: noch keine Kampfrichter/innen eingetragen.")
    return problems


# ---------------------------------------------------------------------------
# Aggregation and ranking (§8, §9.2)
# ---------------------------------------------------------------------------

COUNTING_ROUTINES_PER_APPARATUS = 2


@dataclass(frozen=True)
class ScoredRoutine:
    routine: Hashable
    team: Hashable
    apparatus: Apparatus
    total: int
    execution: int = 0
    difficulty: int = 0

    @property
    def rank_key(self) -> tuple[int, int, int]:
        """Higher is better: the Total, then the E score, then the D score (§8, §9.5)."""
        return (self.total, self.execution, self.difficulty)


@dataclass(frozen=True)
class TeamStanding:
    team: Hashable
    rank: int
    total: int
    pair_totals: dict[int, int]


def published_routines(
    routines: Iterable[ScoredRoutine],
    team_groups: Mapping[Hashable, int],
    up_to_rotation: int,
) -> list[ScoredRoutine]:
    """Routines performed in rotations 1 .. up_to_rotation (§9.2 rotation selector)."""
    return [
        routine
        for routine in routines
        if rotation_of_routine(team_groups[routine.team], routine.apparatus) <= up_to_rotation
    ]


def counting_routines(routines: Iterable[ScoredRoutine]) -> set[Hashable]:
    """The routines that count: the best 2 per team and apparatus (§8).

    Among equal totals the higher E score wins, then the higher D score; if those are equal
    too, the routine earlier in the input (entered first) wins. This does not change any sum.
    """
    by_team_apparatus: dict[tuple[Hashable, Apparatus], list[ScoredRoutine]] = defaultdict(list)
    for routine in routines:
        by_team_apparatus[(routine.team, routine.apparatus)].append(routine)
    counting: set[Hashable] = set()
    for group in by_team_apparatus.values():
        best = sorted(group, key=lambda r: r.rank_key, reverse=True)[:COUNTING_ROUTINES_PER_APPARATUS]
        counting.update(r.routine for r in best)
    return counting


def standings(teams: Sequence[Hashable], routines: Iterable[ScoredRoutine]) -> list[TeamStanding]:
    """Team ranking with per-pair subtotals; equal totals share a rank (§8, §9.2, §11).

    Pass only the routines that should be visible, e.g. from `published_routines`.
    Teams without routines are included with 0 points.
    """
    routines = list(routines)
    counting = counting_routines(routines)
    pair_totals: dict[Hashable, dict[int, int]] = {
        team: dict.fromkeys(PAIR_NUMBERS, 0) for team in teams
    }
    for routine in routines:
        if routine.routine in counting:
            pair_totals[routine.team][routine.apparatus.pair] += routine.total

    order = sorted(teams, key=lambda team: -sum(pair_totals[team].values()))
    result: list[TeamStanding] = []
    for position, team in enumerate(order, start=1):
        total = sum(pair_totals[team].values())
        rank = result[-1].rank if result and result[-1].total == total else position
        result.append(TeamStanding(team, rank, total, pair_totals[team]))
    return result


# ---------------------------------------------------------------------------
# Best per apparatus (§9.5)
# ---------------------------------------------------------------------------

BEST_PLACES = 3


@dataclass(frozen=True)
class Placing:
    place: int
    routine: ScoredRoutine


def best_per_apparatus(routines: Iterable[ScoredRoutine]) -> dict[Apparatus, list[Placing]]:
    """For each of the 8 apparatus (women's first, in pair order), every routine placed 3rd or
    better. Ordered by Total, then E, then D; routines equal in all three share a place, so a
    list can be longer than 3. Apparatus without routines get an empty list."""
    by_apparatus: dict[Apparatus, list[ScoredRoutine]] = defaultdict(list)
    for routine in routines:
        by_apparatus[routine.apparatus].append(routine)
    result: dict[Apparatus, list[Placing]] = {}
    for apparatus in Apparatus:
        placings: list[Placing] = []
        ordered = sorted(by_apparatus[apparatus], key=lambda r: r.rank_key, reverse=True)
        for position, routine in enumerate(ordered, start=1):
            if placings and placings[-1].routine.rank_key == routine.rank_key:
                place = placings[-1].place
            else:
                place = position
            if place > BEST_PLACES:
                break
            placings.append(Placing(place, routine))
        result[apparatus] = placings
    return result
