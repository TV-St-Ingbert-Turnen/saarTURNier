"""Organizer control: run the current competition (spec §2.3, §7, §10).

The pages refresh every 2 seconds through htmx polling. Actions are plain form
posts that call `services.py` and redirect back; the rotation shown on the page
is sent along, so that a stale page or a double click cannot end two rotations.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from competition import results, rules, scoresheet, services
from competition.models import Competition, Gymnast, JudgesPanel, Routine, Team
from competition.rules import (
    APPARATUS_PAIRS,
    Apparatus,
    ApparatusState,
    CompetitionState,
    Gender,
    RotationState,
    RuleViolation,
    ScoreField,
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


TABLET_ONLINE = timedelta(seconds=15)  # tablets refresh every 4 s; three missed refreshes count as offline


@dataclass
class TabletStatus:
    """What organizers see of a judges panel's tablet (§10)."""

    text: str
    ok: bool
    may_hold_scores: bool = False  # offline or with unsent scores: completing now may reject some

    @property
    def level(self) -> str:
        """ok, idle (not logged in yet: a normal state before the panel starts) or warn."""
        if self.ok:
            return "ok"
        return "warn" if self.may_hold_scores else "idle"


def tablet_status(panel: JudgesPanel | None, now: datetime) -> TabletStatus | None:
    if panel is None:
        return None
    if panel.tablet_seen is None:
        return TabletStatus("Tablet noch nicht angemeldet", False)
    if now - panel.tablet_seen > TABLET_ONLINE:
        return TabletStatus(f"Tablet ohne Verbindung seit {timezone.localtime(panel.tablet_seen):%H:%M} Uhr", False, True)
    if panel.tablet_unsent:
        count = panel.tablet_unsent
        return TabletStatus(f"Tablet verbunden, {count} {'Wertung' if count == 1 else 'Wertungen'} noch nicht gesendet", False, True)
    return TabletStatus("Tablet verbunden", True)


@dataclass
class ApparatusView:
    apparatus: Apparatus
    state: ApparatusState
    panel: str  # the judges panel scoring this apparatus
    counts: list[tuple[str, int]]  # team name, routines on this apparatus
    tablet: TabletStatus | None = None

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
    panels = {(panel.pair_number, panel.gender): panel for panel in competition.judges_panels.all()}
    now = timezone.now()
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
                    tablet=tablet_status(panels.get((assignment[pair], apparatus.gender.value)), now),
                )
            )
        pairs.append(view)
    return pairs


def _groups(competition: Competition) -> list[tuple[int | None, list[Team]]]:
    """The teams of each rotation group, in group order; teams without a group last."""
    groups: dict[int | None, list[Team]] = {}
    for team in competition.teams.order_by("name"):
        groups.setdefault(team.group, []).append(team)
    return sorted(groups.items(), key=lambda item: (item[0] is None, item[0] or 0))


@organizer_required
def control(request: HttpRequest) -> HttpResponse:
    competition = _control_competition()
    context: dict = {"competition": competition}
    if competition is not None:
        status = competition.status
        active = status.active_rotation
        pairs = _active_pairs(competition, active) if active else []
        context.update(
            state_label=COMPETITION_STATE_LABELS[CompetitionState(competition.state)],
            rotations=_rotations(competition),
            pair_labels=[APPARATUS_PAIRS[pair].label for pair in rules.PAIR_NUMBERS],
            active_rotation=active,
            pairs=pairs,
            groups=_groups(competition),
            ready_to_end=status.ready_to_end,
            final_pending=status.awaiting_final_publication,
            ready_to_close=status.state == CompetitionState.RUNNING and status.final_published,
            last_rotation=rules.NUM_ROTATIONS,
            checklist=services.setup_checklist(competition) if competition.is_setup else [],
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
        success = f"Durchgang {rotation} ist beendet. Seine Ergebnisse sind noch nicht öffentlich."
    return _run(request, lambda c: services.end_rotation(c, expected_rotation=rotation), success)


def _apparatus_action(request: HttpRequest, apparatus: str, action, success: str) -> HttpResponse:
    try:
        target = Apparatus(apparatus)
    except ValueError:
        messages.error(request, "Unbekanntes Gerät.")
        return redirect("competition:control")
    rotation = _posted_rotation(request)
    return _run(
        request,
        lambda c: action(c, target, expected_rotation=rotation),
        success.format(label=target.label),
    )


@require_POST
@organizer_required
def complete_apparatus(request: HttpRequest, apparatus: str) -> HttpResponse:
    """The organizer completes an apparatus in place of its judges panel (§6.1)."""
    return _apparatus_action(request, apparatus, services.complete_apparatus, "{label} ist abgeschlossen.")


@require_POST
@organizer_required
def reopen_apparatus(request: HttpRequest, apparatus: str) -> HttpResponse:
    return _apparatus_action(request, apparatus, services.reopen_apparatus, "{label} ist wieder geöffnet.")


@require_POST
@organizer_required
def publish_final(request: HttpRequest) -> HttpResponse:
    """Publish the last rotation and the best per apparatus, e.g. at the award ceremony (§9.1)."""
    return _run(request, services.publish_final, "Das Endergebnis ist veröffentlicht.")


@require_POST
@organizer_required
def close(request: HttpRequest) -> HttpResponse:
    return _run(request, services.close_competition, "Der Wettkampf ist abgeschlossen und archiviert.")


# --- Score sheet ----------------------------------------------------------------


@organizer_required
def ranking(request: HttpRequest) -> HttpResponse:
    """The team ranking like the public one (§9.2), but including the active rotation's
    scores, which are not published yet (§2.3)."""
    competition = _control_competition()
    context: dict = {"competition": competition}
    if competition is not None:
        entered = results.load_entered(competition)
        latest = entered.latest_rotation
        rotation, rotation_value = results.selected_rotation(request.GET.get("durchgang", ""), latest)
        published = competition.status.latest_published_rotation
        context.update(
            rows=results.ranking(entered, rotation) if latest else [],
            latest_rotation=latest,
            rotation=rotation,
            rotation_value=rotation_value,
            rotation_choices=range(1, latest),
            includes_unpublished=rotation > published,
            published_rotation=published,
            archived=competition.state == CompetitionState.ARCHIVED,
            pair_labels=[APPARATUS_PAIRS[pair].label for pair in rules.PAIR_NUMBERS],
        )
    return render(request, "competition/organizer_ranking.html", context)


@organizer_required
def best(request: HttpRequest) -> HttpResponse:
    """The best per apparatus (§9.5) with all scores entered so far, including unpublished ones."""
    competition = _control_competition()
    context: dict = {"competition": competition}
    if competition is not None:
        entered = results.load_entered(competition)
        published = competition.status.latest_published_rotation
        context.update(
            best=results.best_per_apparatus(entered) if entered.latest_rotation else [],
            latest_rotation=entered.latest_rotation,
            includes_unpublished=entered.latest_rotation > published,
            published_rotation=published,
            final_published=competition.final_published,
        )
    return render(request, "competition/organizer_best.html", context)


@organizer_required
def scores(request: HttpRequest) -> HttpResponse:
    """All scores of the competition, one table per team like the results (§9.2), editable
    while the competition runs; filterable by rotation and apparatus pair (§2.3)."""
    competition = _control_competition()
    rotation = request.GET.get("rotation", "")
    column = request.GET.get("column", "")
    rotation_filter = int(rotation) if rotation.isdigit() else None
    if column.isdigit() and int(column) in APPARATUS_PAIRS:
        pairs = [int(column)]
    else:
        pairs, column = list(rules.PAIR_NUMBERS), ""
    return render(
        request,
        "competition/scores.html",
        {
            "competition": competition,
            "running": competition is not None and competition.state == CompetitionState.RUNNING,
            "sheets": scoresheet.team_sheets(competition, rotation_filter, pairs) if competition else [],
            "columns": len(pairs),
            "rotation": rotation,
            "column": column,
            "rotation_choices": range(1, rules.NUM_ROTATIONS + 1),
            "column_choices": [(str(pair), APPARATUS_PAIRS[pair].label) for pair in rules.PAIR_NUMBERS],
        },
    )


def _score_field(text: str, score_field: ScoreField) -> int | None:
    text = text.strip()
    return rules.parse_score(text, score_field) if text else None


@require_POST
@organizer_required
def save_cell(request: HttpRequest) -> HttpResponse:
    """Save one cell of the score sheet: create, change or (all fields empty) delete a routine.

    Returns the cell, with an error message if the input was rejected (§4.3, §5.1).
    """
    competition = Competition.objects.current()
    gymnast_id = request.POST.get("gymnast", "")
    gymnast = (
        Gymnast.objects.select_related("team").filter(pk=gymnast_id, team__competition=competition).first()
        if gymnast_id.isdigit() and competition is not None
        else None
    )
    try:
        apparatus = Apparatus(request.POST.get("apparatus", ""))
    except ValueError:
        apparatus = None
    if competition is None or gymnast is None or apparatus is None:
        return HttpResponse("Unbekannte Zelle.", status=400)

    routine = Routine.objects.filter(gymnast=gymnast, apparatus=apparatus.value).first()
    texts = {name: request.POST.get(name, "") for name in ("d", "e", "nd")}
    error = ""
    try:
        if competition.state != CompetitionState.RUNNING:
            raise RuleViolation("Übungen können nur erfasst werden, während der Wettkampf läuft.")
        d = _score_field(texts["d"], ScoreField.DIFFICULTY)
        e = _score_field(texts["e"], ScoreField.EXECUTION)
        nd = _score_field(texts["nd"], ScoreField.NEUTRAL)
        if d is None and e is None and not nd:
            if routine is not None:
                services.delete_routine(routine)
                routine = None
        else:  # an empty field counts as 0 (§5.1)
            routine = services.save_routine(
                routine_id=routine.pk if routine else uuid.uuid4(),
                gymnast=gymnast,
                apparatus=apparatus,
                difficulty=d or 0,
                execution=e or 0,
                neutral=nd or 0,
            )
    except RuleViolation as violation:
        error = str(violation)

    team_routines = list(
        Routine.objects.filter(gymnast__team=gymnast.team, apparatus=apparatus.value).select_related("gymnast__team")
    )
    cell = scoresheet.make_cell(
        competition, gymnast, apparatus, routine, scoresheet.counting_ids(team_routines)
    )
    if error:
        cell.error = error
        cell.values = texts  # keep what was typed
    return render(request, "competition/_score_cell.html", {"cell": cell})
