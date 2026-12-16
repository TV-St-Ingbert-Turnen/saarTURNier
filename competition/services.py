"""Actions on a competition that change state or must run under a lock.

Each action loads the current rows inside a transaction, asks `rules.py`
whether the action is allowed, and saves the result. Rule violations raise
`rules.RuleViolation` with a German message. Section references (§) point to
docs/spec.md.
"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Callable, Iterable

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count

from competition import rules
from competition.models import Competition, Gymnast, JudgesPanel, Routine, Team
from competition.rules import Apparatus, CompetitionState, CompetitionStatus, Gender, RuleViolation

User = get_user_model()


def setup_problems(competition: Competition) -> list[str]:
    """What still prevents starting the competition (§7.1). Empty if ready."""
    team_groups = dict(competition.teams.values_list("id", "group"))
    panels = competition.judges_panels.annotate(num_judges=Count("judges"))
    judges_per_panel = {panel.label: panel.num_judges for panel in panels}
    return rules.check_ready_to_start(competition.num_groups, team_groups, judges_per_panel)


def _username(competition: Competition, pair_number: int, gender: Gender) -> str:
    base = f"{competition.date:%Y-%m-%d}-kg{pair_number}-{gender.value.lower()}"
    username, suffix = base, 2
    while User.objects.filter(username=username).exists():
        username, suffix = f"{base}-{suffix}", suffix + 1
    return username


@transaction.atomic
def sync_judges_panels(competition: Competition) -> None:
    """Create or remove judges panels so that they match the number of groups (§2.2).

    Panels that are still needed are kept, with their judges and logins. New
    logins get no usable password until the organizer prints the logins.
    """
    competition = Competition.objects.select_for_update().get(pk=competition.pk)
    if not competition.is_setup:
        raise RuleViolation("Kampfgerichte können nur in der Vorbereitung geändert werden.")
    wanted = {
        (number, gender)
        for number in range(1, rules.num_panel_pairs(competition.num_groups) + 1)
        for gender in Gender
    }
    existing = {(panel.pair_number, Gender(panel.gender)): panel for panel in competition.judges_panels.all()}
    surplus = [panel.user_id for key, panel in existing.items() if key not in wanted]
    User.objects.filter(pk__in=surplus).delete()  # deletes the panels too
    for number, gender in sorted(wanted - existing.keys()):
        user = User(username=_username(competition, number, gender))
        user.set_unusable_password()
        user.save()
        JudgesPanel.objects.create(competition=competition, pair_number=number, gender=gender, user=user)


def _new_password() -> str:
    """A readable random password, e.g. "k7mq-x3fa-p9re" (no 0/o, 1/l/i)."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


@transaction.atomic
def new_passwords(panels: Iterable[JudgesPanel]) -> list[tuple[JudgesPanel, str]]:
    """Give judges panels new passwords and return them for printing (§2.2).

    A password can be shown only now. Tablets logged in with an old password are logged out.
    """
    result = []
    for panel in panels:
        if panel.competition.is_archived:
            raise RuleViolation("Archivierte Wettkämpfe können nicht geändert werden.")
        password = _new_password()
        panel.user.set_password(password)
        panel.user.save(update_fields=["password"])
        result.append((panel, password))
    return result


@transaction.atomic
def distribute_teams(competition: Competition) -> None:
    """Distribute all teams to the rotation groups automatically (§3.2)."""
    competition = Competition.objects.select_for_update().get(pk=competition.pk)
    if not competition.is_setup:
        raise RuleViolation("Riegen können nur in der Vorbereitung geändert werden.")
    teams = list(competition.teams.order_by("name"))
    for group, members in rules.distribute_teams(teams, competition.num_groups).items():
        for team in members:
            team.group = group
    Team.objects.bulk_update(teams, ["group"])


def _transition(
    competition: Competition, change: Callable[[Competition, CompetitionStatus], CompetitionStatus]
) -> Competition:
    with transaction.atomic():
        locked = Competition.objects.select_for_update().get(pk=competition.pk)
        locked.set_status(change(locked, locked.status))
        locked.save(update_fields=["state", "ended_rotations", "completed_apparatus"])
    return locked


def start_competition(competition: Competition) -> Competition:
    """Start the competition and its first rotation (§7.1)."""
    return _transition(competition, lambda c, status: status.start(setup_problems(c)))


def _expect_rotation(status: CompetitionStatus, expected_rotation: int | None) -> None:
    """Guard against stale pages and double clicks: the action was meant for this rotation."""
    if expected_rotation is not None and status.active_rotation != expected_rotation:
        raise RuleViolation(
            f"Durchgang {expected_rotation} ist nicht mehr aktiv. Die Seite war nicht mehr aktuell."
        )


def complete_apparatus(
    competition: Competition, apparatus: Apparatus, expected_rotation: int | None = None
) -> Competition:
    def change(c, status):
        _expect_rotation(status, expected_rotation)
        return status.complete_apparatus(apparatus)

    return _transition(competition, change)


def reopen_apparatus(
    competition: Competition, apparatus: Apparatus, expected_rotation: int | None = None
) -> Competition:
    def change(c, status):
        _expect_rotation(status, expected_rotation)
        return status.reopen_apparatus(apparatus)

    return _transition(competition, change)


def end_rotation(competition: Competition, expected_rotation: int | None = None) -> Competition:
    """Publish the active rotation and start the next one (§7.6)."""

    def change(c, status):
        _expect_rotation(status, expected_rotation)
        return status.end_rotation()

    return _transition(competition, change)


def close_competition(competition: Competition) -> Competition:
    return _transition(competition, lambda c, status: status.close())


def save_routine(
    *,
    routine_id: uuid.UUID,
    gymnast: Gymnast,
    apparatus: Apparatus,
    difficulty: int,
    execution: int,
    neutral: int,
) -> Routine:
    """Create or update a routine. Idempotent: resending the same id updates it (§10).

    The team row is locked, so that two tablets cannot both add a 4th routine.
    Who may save (judges panel, apparatus state) is checked by the caller.
    """
    with transaction.atomic():
        Team.objects.select_for_update().get(pk=gymnast.team_id)
        routine = Routine.objects.filter(pk=routine_id).first() or Routine(id=routine_id)
        routine.gymnast = gymnast
        routine.apparatus = apparatus
        routine.difficulty = difficulty
        routine.execution = execution
        routine.neutral = neutral
        try:
            routine.full_clean()
        except ValidationError as error:
            raise RuleViolation(" ".join(error.messages)) from None
        routine.save()
    return routine


def delete_routine(routine: Routine) -> None:
    """Routines can be deleted only while the competition is running (§2.3)."""
    if routine.gymnast.team.competition.state != CompetitionState.RUNNING:
        raise RuleViolation("Übungen können nur gelöscht werden, während der Wettkampf läuft.")
    routine.delete()


def delete_gymnast(gymnast: Gymnast) -> None:
    """A gymnast with routines can be renamed but not deleted (§4.1)."""
    rules.check_gymnast_deletable(gymnast.routines.exists())
    gymnast.delete()
