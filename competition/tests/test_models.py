"""Models and services: the rules hold when data is stored (spec §1, §2.2, §3.2, §4, §7)."""

from __future__ import annotations

import datetime
import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from competition import services
from django.contrib.auth import get_user_model

from competition.models import Competition, Judge, Routine, Team
from competition.rules import Apparatus, CompetitionState, Gender, RuleViolation
from competition.tests.conftest import make_competition, make_gymnast, make_team

pytestmark = pytest.mark.django_db

User = get_user_model()


def archive(competition: Competition) -> None:
    competition.state = CompetitionState.ARCHIVED
    competition.save()


# --- Competitions over time (§1) ----------------------------------------------


def test_only_one_competition_may_be_not_archived():
    make_competition()
    second = Competition(name="Zweiter", date=datetime.date(2027, 9, 1), num_groups=2)
    with pytest.raises(ValidationError):
        second.full_clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        second.save()


def test_several_competitions_per_year_once_the_previous_is_archived():
    first = make_competition(date=datetime.date(2027, 3, 14))
    archive(first)
    second = Competition(name="Herbst", date=datetime.date(2027, 9, 1), num_groups=3)
    second.full_clean()
    second.save()
    assert Competition.objects.current() == second
    assert Competition.objects.count() == 2


def test_archived_competition_cannot_be_changed():
    competition = make_competition()
    archive(competition)
    competition.name = "Neu"
    with pytest.raises(ValidationError):
        competition.full_clean()


def test_status_round_trip():
    competition = make_competition(num_groups=2)
    status = competition.status.start([]).complete_apparatus(Apparatus.FLOOR_MEN)
    competition.set_status(status)
    competition.save()
    competition.refresh_from_db()
    assert competition.status == status


# --- Teams and groups (§3.2, §7.1) ---------------------------------------------


def test_new_teams_go_to_the_smallest_group():
    competition = make_competition(num_groups=3)
    groups = [make_team(competition).group for _ in range(5)]
    assert groups == [1, 2, 3, 1, 2]


def test_manual_group_is_kept_and_checked():
    competition = make_competition(num_groups=2)
    assert make_team(competition, group=2).group == 2
    team = Team(competition=competition, name="Zu viel", group=3)
    with pytest.raises(ValidationError):
        team.full_clean()


def test_distribute_teams_balances_groups():
    competition = make_competition(num_groups=2)
    for _ in range(5):
        make_team(competition, group=1)
    services.distribute_teams(competition)
    sizes = sorted(competition.teams.filter(group=g).count() for g in (1, 2))
    assert sizes == [2, 3]


def test_teams_are_locked_after_the_start(ready_competition):
    services.start_competition(ready_competition)
    ready_competition.refresh_from_db()
    with pytest.raises(ValidationError):
        Team(competition=ready_competition, name="Nachzügler").full_clean()
    team = ready_competition.teams.first()
    team.group = 2 if team.group == 1 else 1
    with pytest.raises(ValidationError):
        team.full_clean()
    with pytest.raises(RuleViolation):
        services.distribute_teams(ready_competition)


# --- Team members (§4.1) -------------------------------------------------------


def test_gymnast_with_routines_can_be_renamed_but_not_deleted(running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    services.save_routine(
        routine_id=uuid.uuid4(), gymnast=gymnast, apparatus=Apparatus.FLOOR_WOMEN,
        difficulty=3000, execution=8000, neutral=0,
    )
    gymnast.name = "Neuer Name"
    gymnast.full_clean()
    gymnast.save()
    with pytest.raises(RuleViolation):
        services.delete_gymnast(gymnast)
    with pytest.raises(ProtectedError):
        gymnast.delete()


def test_gymnast_without_routines_can_be_deleted(ready_competition):
    gymnast = make_gymnast(ready_competition.teams.first())
    services.delete_gymnast(gymnast)
    assert not ready_competition.teams.first().gymnasts.exists()


def test_team_members_stay_editable_while_running(ready_competition):
    services.start_competition(ready_competition)
    team = ready_competition.teams.first()
    team.refresh_from_db()
    gymnast = make_gymnast(team)
    gymnast.full_clean()


# --- Judges panels, created by the system (§2.2) -------------------------------


def _panels(competition):
    return sorted((p.pair_number, p.gender) for p in competition.judges_panels.all())


@pytest.mark.parametrize(("num_groups", "num_panels"), [(4, 8), (3, 8), (2, 4), (1, 2)])
def test_judges_panels_are_created_for_the_number_of_groups(num_groups, num_panels):
    competition = make_competition(num_groups=num_groups)
    services.sync_judges_panels(competition)
    assert competition.judges_panels.count() == num_panels
    assert all(not panel.user.has_usable_password() for panel in competition.judges_panels.all())


def test_changing_the_number_of_groups_keeps_needed_panels():
    competition = make_competition(num_groups=4)
    services.sync_judges_panels(competition)
    first = competition.judges_panels.get(pair_number=1, gender=Gender.WOMEN)
    Judge.objects.create(panel=first, name="Erika")
    competition.num_groups = 2
    competition.save()
    services.sync_judges_panels(competition)
    assert _panels(competition) == [(1, "M"), (1, "W"), (2, "M"), (2, "W")]
    assert competition.judges_panels.get(pk=first.pk).judges.get().name == "Erika"
    assert User.objects.filter(judges_panel__isnull=True, is_superuser=False).count() == 0


def test_panel_labels_and_routes_follow_the_number_of_groups(ready_competition):
    panel = ready_competition.judges_panels.get(pair_number=1, gender=Gender.MEN)
    assert panel.label == "Kampfgericht 1 (männlich): Boden, Reck"
    assert list(panel.route().values()) == [
        Apparatus.FLOOR_MEN, Apparatus.HORIZONTAL_BAR, Apparatus.HORIZONTAL_BAR, Apparatus.FLOOR_MEN
    ]


def test_usernames_are_unique_across_competitions():
    old = make_competition(date=datetime.date(2027, 3, 14))
    services.sync_judges_panels(old)
    archive(old)
    new = make_competition(date=datetime.date(2027, 3, 14), num_groups=1)
    services.sync_judges_panels(new)
    usernames = list(User.objects.filter(judges_panel__isnull=False).values_list("username", flat=True))
    assert len(usernames) == len(set(usernames)) == 6
    assert "2027-03-14-kg1-w-2" in usernames


def test_panels_are_locked_after_the_start(ready_competition):
    competition = services.start_competition(ready_competition)
    with pytest.raises(RuleViolation):
        services.sync_judges_panels(competition)


def test_new_passwords_can_be_used_to_log_in(ready_competition):
    panels = list(ready_competition.judges_panels.all())
    credentials = services.new_passwords(panels)
    assert len(credentials) == 4
    panel, password = credentials[0]
    panel.user.refresh_from_db()
    assert panel.user.check_password(password)
    assert len({password for _, password in credentials}) == 4


def test_no_new_passwords_for_archived_competitions(ready_competition):
    archive(ready_competition)
    with pytest.raises(RuleViolation):
        services.new_passwords(ready_competition.judges_panels.all())


# --- Starting and state transitions (§7) ----------------------------------------


def test_cannot_start_while_a_panel_has_no_judge(ready_competition):
    Judge.objects.filter(panel__pair_number=2).first().delete()
    problems = services.setup_problems(ready_competition)
    assert len(problems) == 1
    assert "noch keine Kampfrichter/innen" in problems[0]
    with pytest.raises(RuleViolation):
        services.start_competition(ready_competition)


def test_cannot_start_without_teams_or_judges_panels():
    competition = make_competition()
    problems = services.setup_problems(competition)
    assert any("Mannschaften" in p for p in problems)
    assert any("Kampfgerichte" in p for p in problems)


def test_full_state_cycle_is_stored(ready_competition):
    competition = services.start_competition(ready_competition)
    for _ in range(4):
        rotation = competition.status.active_rotation
        for apparatus in sorted(
            a for a in Apparatus if competition.status.apparatus_state(rotation, a) is not None
        ):
            competition = services.complete_apparatus(competition, apparatus)
        competition = services.end_rotation(competition)
    competition = services.publish_final(competition)
    competition = services.close_competition(competition)
    competition.refresh_from_db()
    assert competition.state == CompetitionState.ARCHIVED
    assert competition.ended_rotations == 4
    assert competition.final_published


def test_reopen_apparatus_is_stored(ready_competition):
    competition = services.start_competition(ready_competition)
    competition = services.complete_apparatus(competition, Apparatus.FLOOR_WOMEN)
    competition = services.reopen_apparatus(competition, Apparatus.FLOOR_WOMEN)
    competition.refresh_from_db()
    assert competition.completed_apparatus == []


# --- Routines (§4.3, §5, §10) ---------------------------------------------------


def _save(gymnast, apparatus=Apparatus.FLOOR_WOMEN, routine_id=None, **scores):
    scores = {"difficulty": 3000, "execution": 8000, "neutral": 0} | scores
    return services.save_routine(
        routine_id=routine_id or uuid.uuid4(), gymnast=gymnast, apparatus=apparatus, **scores
    )


def test_resending_a_routine_is_idempotent(running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    routine_id = uuid.uuid4()
    _save(gymnast, routine_id=routine_id)
    _save(gymnast, routine_id=routine_id, execution=8500)
    routine = Routine.objects.get()
    assert routine.pk == routine_id
    assert routine.total == 11500


def test_fourth_routine_per_team_and_apparatus_is_rejected(running_competition):
    team = running_competition.teams.first()
    for _ in range(3):
        _save(make_gymnast(team))
    with pytest.raises(RuleViolation):
        _save(make_gymnast(team))
    assert Routine.objects.count() == 3


def test_second_routine_of_a_gymnast_on_an_apparatus_is_rejected(running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    _save(gymnast)
    with pytest.raises(RuleViolation):
        _save(gymnast)


def test_routine_on_apparatus_of_other_gender_is_rejected(running_competition):
    gymnast = make_gymnast(running_competition.teams.first(), Gender.MEN)
    with pytest.raises(RuleViolation):
        _save(gymnast, Apparatus.UNEVEN_BARS)


@pytest.mark.parametrize("scores", [{"execution": 10500}, {"difficulty": -1}, {"neutral": -100}])
def test_invalid_scores_are_rejected(running_competition, scores):
    gymnast = make_gymnast(running_competition.teams.first())
    with pytest.raises(RuleViolation):
        _save(gymnast, **scores)


def test_negative_total_counts_as_zero(running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    assert _save(gymnast, difficulty=0, execution=500, neutral=1000).total == 0


def test_routine_rotation_follows_from_the_schedule(running_competition):
    team = running_competition.teams.get(name="TV B")  # group 2 starts on vault
    routine = _save(make_gymnast(team, Gender.MEN), Apparatus.VAULT_MEN)
    assert routine.rotation == 1
    routine = _save(make_gymnast(team, Gender.MEN), Apparatus.FLOOR_MEN)
    assert routine.rotation == 4


def test_routines_of_archived_competitions_are_read_only(running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    archive(running_competition)
    with pytest.raises(RuleViolation):
        _save(gymnast)


def test_routines_can_only_be_entered_while_running(ready_competition):
    gymnast = make_gymnast(ready_competition.teams.first())
    with pytest.raises(RuleViolation, match="während der Wettkampf läuft"):
        _save(gymnast)


# --- Moving team members (§4.1) -------------------------------------------------


def test_gymnast_can_move_to_another_team_during_setup(ready_competition):
    first, second = ready_competition.teams.order_by("name")
    gymnast = make_gymnast(first)
    gymnast.team = second
    gymnast.full_clean()
    gymnast.save()
    assert list(second.gymnasts.all()) == [gymnast]


def test_gymnast_cannot_move_to_another_competition(ready_competition):
    gymnast = make_gymnast(ready_competition.teams.first())
    archive(ready_competition)
    other = make_competition(date=datetime.date(2028, 3, 12))
    gymnast.team = make_team(other)
    with pytest.raises(ValidationError):
        gymnast.full_clean()


def test_gymnast_with_routines_cannot_move(running_competition):
    first, second = running_competition.teams.order_by("name")
    gymnast = make_gymnast(first)
    _save(gymnast)
    gymnast.team = second
    with pytest.raises(ValidationError):
        gymnast.full_clean()
