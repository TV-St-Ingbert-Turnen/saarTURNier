"""Actions on a competition that change state or must run under a lock.

Each action loads the current rows inside a transaction, asks `rules.py`
whether the action is allowed, and saves the result. Rule violations raise
`rules.RuleViolation` with a German message. Section references (§) point to
docs/spec.md.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from django.core.exceptions import ValidationError
from django.db import transaction

from competition import rules
from competition.models import Competition, Gymnast, Routine, Team
from competition.rules import Apparatus, CompetitionStatus, RuleViolation


def setup_problems(competition: Competition) -> list[str]:
    """What still prevents starting the competition (§7.1). Empty if ready."""
    team_groups = dict(competition.teams.values_list("id", "group"))
    return rules.check_ready_to_start(competition.num_groups, team_groups, panel_pair_assignment(competition))


def panel_pair_assignment(competition: Competition) -> dict[int, int]:
    """{apparatus pair: judges panel pair id}."""
    return dict(competition.panel_pair_assignments.values_list("apparatus_pair", "panel_pair_id"))


def panel_pair_routes(competition: Competition) -> dict[str, dict[int, int | None]]:
    """For each judges panel pair, the apparatus pair it judges in each rotation (§2.2)."""
    assignment = panel_pair_assignment(competition)
    return {
        pair.name: rules.panel_pair_route(competition.num_groups, assignment, pair.id)
        for pair in competition.judges_panel_pairs.all()
    }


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


def complete_apparatus(competition: Competition, apparatus: Apparatus) -> Competition:
    return _transition(competition, lambda c, status: status.complete_apparatus(apparatus))


def reopen_apparatus(competition: Competition, apparatus: Apparatus) -> Competition:
    return _transition(competition, lambda c, status: status.reopen_apparatus(apparatus))


def end_rotation(competition: Competition) -> Competition:
    """Publish the active rotation and start the next one (§7.6)."""
    return _transition(competition, lambda c, status: status.end_rotation())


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


def delete_gymnast(gymnast: Gymnast) -> None:
    """A gymnast with routines can be renamed but not deleted (§4.1)."""
    rules.check_gymnast_deletable(gymnast.routines.exists())
    gymnast.delete()
