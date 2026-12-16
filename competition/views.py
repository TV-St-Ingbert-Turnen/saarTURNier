"""Organizer control: run the current competition (spec §2.3, §7, §10).

The pages refresh every 2 seconds through htmx polling. Actions are plain form
posts that call `services.py` and redirect back; the rotation shown on the page
is sent along, so that a stale page or a double click cannot end two rotations.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from competition import rules, services
from competition.models import Competition, Routine
from competition.rules import (
    APPARATUS_PAIRS,
    Apparatus,
    ApparatusState,
    CompetitionState,
    Gender,
    RotationState,
    RuleViolation,
)

COMPETITION_STATE_LABELS = {
    CompetitionState.SETUP: "Vorbereitung",
    CompetitionState.RUNNING: "Läuft",
    CompetitionState.ARCHIVED: "Archiviert",
}
ROTATION_STATE_LABELS = {
    RotationState.PENDING: "ausstehend",
    RotationState.ACTIVE: "aktiv",
    RotationState.COMPLETED: "beendet",
}
APPARATUS_STATE_LABELS = {
    ApparatusState.INACTIVE: "inaktiv",
    ApparatusState.OPEN: "offen",
    ApparatusState.COMPLETED: "abgeschlossen",
}


def organizer_required(view):
    """Organizers log in through the admin login; judges panels are not staff."""
    return staff_member_required(view, login_url="admin:login")


def _control_competition() -> Competition | None:
    """The competition to control: the one not archived, else the most recent archived one."""
    return Competition.objects.current() or Competition.objects.first()


# --- Control page ------------------------------------------------------------


@dataclass
class ApparatusView:
    apparatus: Apparatus
    state: ApparatusState
    panel: str  # the judges panel scoring this apparatus
    counts: list[tuple[str, int]]  # team name, routines on this apparatus

    @property
    def label(self) -> str:
        return self.apparatus.label

    @property
    def state_label(self) -> str:
        return APPARATUS_STATE_LABELS[self.state]


@dataclass
class PairView:
    number: int
    label: str
    group: int
    teams: list[str]
    apparatus: list[ApparatusView] = field(default_factory=list)
    completed: bool = False


@dataclass
class RotationView:
    number: int
    state: RotationState
    groups: list[str]  # per apparatus pair: "Riege g" or "frei"

    @property
    def state_label(self) -> str:
        return ROTATION_STATE_LABELS[self.state]


def _rotations(competition: Competition) -> list[RotationView]:
    status = competition.status
    return [
        RotationView(
            number=rotation,
            state=status.rotation_state(rotation),
            groups=[
                f"Riege {group}" if (group := rules.group_on_pair(competition.num_groups, rotation, pair)) else "frei"
                for pair in rules.PAIR_NUMBERS
            ],
        )
        for rotation in range(1, rules.NUM_ROTATIONS + 1)
    ]


def _active_pairs(competition: Competition, rotation: int) -> list[PairView]:
    status = competition.status
    teams_by_group: dict[int, list] = {}
    for team in competition.teams.order_by("name"):
        teams_by_group.setdefault(team.group, []).append(team)
    counts = {
        (row["gymnast__team_id"], row["apparatus"]): row["count"]
        for row in Routine.objects.filter(gymnast__team__competition=competition)
        .values("gymnast__team_id", "apparatus")
        .annotate(count=Count("id"))
        .order_by()
    }
    assignment = rules.default_panel_pair_assignment(competition.num_groups)
    pairs = []
    for pair in sorted(rules.pairs_in_use(competition.num_groups, rotation)):
        group = rules.group_on_pair(competition.num_groups, rotation, pair)
        teams = teams_by_group.get(group, [])
        view = PairView(
            number=pair,
            label=APPARATUS_PAIRS[pair].label,
            group=group,
            teams=[team.name for team in teams],
            completed=status.pair_completed(rotation, pair),
        )
        for apparatus in APPARATUS_PAIRS[pair].apparatus:
            view.apparatus.append(
                ApparatusView(
                    apparatus=apparatus,
                    state=status.apparatus_state(rotation, apparatus),
                    panel=rules.panel_label(competition.num_groups, assignment[pair], apparatus.gender),
                    counts=[(team.name, counts.get((team.id, apparatus.value), 0)) for team in teams],
                )
            )
        pairs.append(view)
    return pairs


@organizer_required
def control(request: HttpRequest) -> HttpResponse:
    competition = _control_competition()
    context: dict = {"competition": competition}
    if competition is not None:
        status = competition.status
        active = status.active_rotation
        context.update(
            state_label=COMPETITION_STATE_LABELS[CompetitionState(competition.state)],
            rotations=_rotations(competition),
            pair_labels=[APPARATUS_PAIRS[pair].label for pair in rules.PAIR_NUMBERS],
            active_rotation=active,
            pairs=_active_pairs(competition, active) if active else [],
            ready_to_end=status.ready_to_end,
            all_rotations_ended=status.ended_rotations == rules.NUM_ROTATIONS,
            setup_problems=services.setup_problems(competition) if competition.is_setup else [],
            max_routines=rules.MAX_ROUTINES_PER_TEAM_APPARATUS,
        )
    return render(request, "competition/control.html", context)


def _run(request: HttpRequest, action, success: str) -> HttpResponse:
    competition = Competition.objects.current()
    if competition is None:
        messages.error(request, "Es gibt keinen laufenden Wettkampf.")
        return redirect("competition:control")
    try:
        action(competition)
    except RuleViolation as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success)
    return redirect("competition:control")


def _posted_rotation(request: HttpRequest) -> int | None:
    value = request.POST.get("rotation", "")
    return int(value) if value.isdigit() else None


@require_POST
@organizer_required
def start(request: HttpRequest) -> HttpResponse:
    return _run(request, services.start_competition, "Der Wettkampf ist gestartet. Durchgang 1 läuft.")


@require_POST
@organizer_required
def end_rotation(request: HttpRequest) -> HttpResponse:
    rotation = _posted_rotation(request)
    if rotation is None:
        messages.error(request, "Kein Durchgang angegeben.")
        return redirect("competition:control")
    if rotation < rules.NUM_ROTATIONS:
        success = f"Durchgang {rotation} ist beendet und veröffentlicht. Durchgang {rotation + 1} läuft."
    else:
        success = f"Durchgang {rotation} ist beendet und veröffentlicht."
    return _run(request, lambda c: services.end_rotation(c, expected_rotation=rotation), success)


@require_POST
@organizer_required
def reopen_apparatus(request: HttpRequest, apparatus: str) -> HttpResponse:
    try:
        target = Apparatus(apparatus)
    except ValueError:
        messages.error(request, "Unbekanntes Gerät.")
        return redirect("competition:control")
    rotation = _posted_rotation(request)
    return _run(
        request,
        lambda c: services.reopen_apparatus(c, target, expected_rotation=rotation),
        f"{target.label} ist wieder geöffnet.",
    )


@require_POST
@organizer_required
def close(request: HttpRequest) -> HttpResponse:
    return _run(request, services.close_competition, "Der Wettkampf ist abgeschlossen und archiviert.")


# --- Score overview ------------------------------------------------------------


@dataclass
class ScoreRow:
    routine: Routine
    rotation: int
    published: bool

    @property
    def apparatus(self) -> Apparatus:
        return Apparatus(self.routine.apparatus)

    @property
    def d(self) -> str:
        return rules.format_score(self.routine.difficulty)

    @property
    def e(self) -> str:
        return rules.format_score(self.routine.execution)

    @property
    def nd(self) -> str:
        return rules.format_score(self.routine.neutral)

    @property
    def total(self) -> str:
        return rules.format_score(self.routine.total)


@organizer_required
def scores(request: HttpRequest) -> HttpResponse:
    """All scores of the competition, filterable by rotation and apparatus (§2.3)."""
    competition = _control_competition()
    rotation = request.GET.get("rotation", "")
    apparatus = request.GET.get("apparatus", "")
    rows: list[ScoreRow] = []
    if competition is not None:
        published = competition.status.latest_published_rotation
        routines = Routine.objects.filter(gymnast__team__competition=competition).select_related("gymnast__team")
        if apparatus in Apparatus._value2member_map_:
            routines = routines.filter(apparatus=apparatus)
        for routine in routines:
            row = ScoreRow(routine, routine.rotation, routine.rotation <= published)
            if rotation.isdigit() and row.rotation != int(rotation):
                continue
            rows.append(row)
        order = list(Apparatus)
        rows.sort(
            key=lambda r: (
                r.rotation, r.apparatus.pair, order.index(r.apparatus), r.routine.gymnast.team.name,
                r.routine.gymnast.name,
            )
        )
    return render(
        request,
        "competition/scores.html",
        {
            "competition": competition,
            "running": competition is not None and competition.state == CompetitionState.RUNNING,
            "rows": rows,
            "rotation": rotation,
            "apparatus": apparatus,
            "rotation_choices": range(1, rules.NUM_ROTATIONS + 1),
            "apparatus_choices": [(a.value, a.label) for a in sorted(Apparatus, key=lambda a: (a.pair, a.gender != Gender.WOMEN))],
        },
    )
