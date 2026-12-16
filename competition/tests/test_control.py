"""Organizer control: start, rotations, reopening, closing, score overview (spec §2.3, §7)."""

from __future__ import annotations

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from competition import services
from competition.models import Competition
from competition.rules import Apparatus, CompetitionState, Gender
from competition.tests.conftest import make_competition, make_gymnast

pytestmark = pytest.mark.django_db

User = get_user_model()


@pytest.fixture
def organizer(client):
    client.force_login(User.objects.create_user("orga", password="x", is_staff=True, is_superuser=True))
    return client


def complete_all(competition: Competition) -> Competition:
    rotation = competition.status.active_rotation
    for apparatus in Apparatus:
        if competition.status.apparatus_state(rotation, apparatus) is not None:
            competition = services.complete_apparatus(competition, apparatus)
    return competition


def post(client, name, *args, **data):
    return client.post(reverse(f"competition:{name}", args=args), data, follow=True)


def messages_of(response) -> list[str]:
    return [str(message) for message in response.context["messages"]]


# --- Access ----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["control", "scores"])
def test_visitors_are_sent_to_the_login(client, name):
    response = client.get(reverse(f"competition:{name}"))
    assert response.status_code == 302
    assert reverse("admin:login") in response["Location"]


def test_judges_panels_have_no_access(client, ready_competition):
    panel = ready_competition.judges_panels.first()
    client.force_login(panel.user)
    assert client.get(reverse("competition:control")).status_code == 302
    client.post(reverse("competition:start"))
    ready_competition.refresh_from_db()
    assert ready_competition.state == CompetitionState.SETUP


def test_actions_need_post(organizer, ready_competition):
    assert organizer.get(reverse("competition:start")).status_code == 405


# --- Setup and start ---------------------------------------------------------------


def test_without_competition_the_page_offers_to_create_one(organizer):
    content = organizer.get(reverse("competition:control")).content.decode()
    assert reverse("admin:competition_competition_add") in content


def test_start_is_blocked_while_setup_has_problems(organizer):
    competition = make_competition()
    services.sync_judges_panels(competition)
    content = organizer.get(reverse("competition:control")).content.decode()
    assert "noch keine Kampfrichter/innen" in content
    response = post(organizer, "start")
    assert "kann noch nicht starten" in messages_of(response)[0]
    competition.refresh_from_db()
    assert competition.state == CompetitionState.SETUP


def test_start_begins_rotation_1(organizer, ready_competition):
    response = post(organizer, "start")
    assert "Durchgang 1 läuft" in messages_of(response)[0]
    ready_competition.refresh_from_db()
    assert ready_competition.status.active_rotation == 1
    assert "Durchgang 1" in response.content.decode()


# --- Running rotations ---------------------------------------------------------------


def test_active_rotation_shows_apparatus_states_and_counts(organizer, running_competition):
    team = running_competition.teams.get(group=1)  # group 1 starts on floor
    gymnast = make_gymnast(team, Gender.WOMEN)
    services.save_routine(
        routine_id=uuid.uuid4(), gymnast=gymnast, apparatus=Apparatus.FLOOR_WOMEN,
        difficulty=3000, execution=8000, neutral=0,
    )
    services.complete_apparatus(running_competition, Apparatus.FLOOR_MEN)
    response = organizer.get(reverse("competition:control"))
    pairs = response.context["pairs"]
    assert [pair.number for pair in pairs] == [1, 2]  # 2 groups: floor and vault in rotation 1
    floor = pairs[0]
    women, men = floor.apparatus
    assert women.state == "OPEN" and men.state == "COMPLETED"
    assert women.counts == [(team.name, 1)]
    assert women.panel == "Kampfgericht 1 Turnerinnen: Boden, Stufenbarren"
    content = response.content.decode()
    assert "1 von 3" in content
    assert "Wieder öffnen" in content
    assert not response.context["ready_to_end"]


def test_rotation_can_only_end_when_all_apparatus_are_completed(organizer, running_competition):
    response = post(organizer, "end_rotation", rotation=1)
    assert "erst beendet werden" in messages_of(response)[0]
    complete_all(running_competition)
    response = post(organizer, "end_rotation", rotation=1)
    assert "Durchgang 2 läuft" in messages_of(response)[0]
    running_competition.refresh_from_db()
    assert running_competition.status.latest_published_rotation == 1
    assert running_competition.status.active_rotation == 2


def test_a_double_click_does_not_end_two_rotations(organizer, running_competition):
    competition = complete_all(running_competition)
    post(organizer, "end_rotation", rotation=1)
    complete_all(Competition.objects.get(pk=competition.pk))
    response = post(organizer, "end_rotation", rotation=1)  # the same, stale page again
    assert "nicht mehr aktiv" in messages_of(response)[0]
    competition.refresh_from_db()
    assert competition.ended_rotations == 1


def test_reopen_an_apparatus(organizer, running_competition):
    services.complete_apparatus(running_competition, Apparatus.VAULT_MEN)
    response = post(organizer, "reopen_apparatus", "VT_M", rotation=1)
    assert "wieder geöffnet" in messages_of(response)[0]
    running_competition.refresh_from_db()
    assert running_competition.completed_apparatus == []


def test_reopen_on_a_stale_page_is_rejected(organizer, running_competition):
    complete_all(running_competition)
    post(organizer, "end_rotation", rotation=1)
    # Vault is in use in rotations 1 and 2; a page from rotation 1 must not reopen it in rotation 2.
    competition = services.complete_apparatus(Competition.objects.get(pk=running_competition.pk), Apparatus.VAULT_MEN)
    response = post(organizer, "reopen_apparatus", "VT_M", rotation=1)
    assert "nicht mehr aktiv" in messages_of(response)[0]
    competition.refresh_from_db()
    assert competition.completed_apparatus == ["VT_M"]


def test_unknown_apparatus_is_rejected(organizer, running_competition):
    response = post(organizer, "reopen_apparatus", "XX", rotation=1)
    assert "Unbekanntes Gerät" in messages_of(response)[0]


def test_close_after_the_last_rotation_and_offer_a_new_competition(organizer, running_competition):
    response = post(organizer, "close")
    assert "erst nach dem letzten Durchgang" in messages_of(response)[0]
    competition = running_competition
    for rotation in range(1, 5):
        competition = complete_all(Competition.objects.get(pk=competition.pk))
        post(organizer, "end_rotation", rotation=rotation)
    response = organizer.get(reverse("competition:control"))
    assert response.context["all_rotations_ended"]
    response = post(organizer, "close")
    assert "archiviert" in messages_of(response)[0]
    assert "Neuen Wettkampf anlegen" in response.content.decode()


def test_control_page_polls_every_two_seconds(organizer, running_competition):
    content = organizer.get(reverse("competition:control")).content.decode()
    assert 'hx-trigger="every 2s"' in content
    assert "competition/vendor/htmx.min.js" in content


# --- Score overview ------------------------------------------------------------------


def _routine(team, gender, apparatus, execution=8000):
    return services.save_routine(
        routine_id=uuid.uuid4(), gymnast=make_gymnast(team, gender), apparatus=apparatus,
        difficulty=3000, execution=execution, neutral=0,
    )


def test_score_overview_filters_by_rotation_and_apparatus(organizer, running_competition):
    team_a = running_competition.teams.get(group=1)
    _routine(team_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN)  # group 1: rotation 1
    _routine(team_a, Gender.MEN, Apparatus.VAULT_MEN)  # group 1: rotation 2
    url = reverse("competition:scores")

    assert len(organizer.get(url).context["rows"]) == 2
    rows = organizer.get(url + "?rotation=2").context["rows"]
    assert [row.apparatus for row in rows] == [Apparatus.VAULT_MEN]
    rows = organizer.get(url + "?apparatus=FX_W").context["rows"]
    assert [row.rotation for row in rows] == [1]
    assert organizer.get(url + "?rotation=3").context["rows"] == []


def test_score_overview_shows_scores_and_publication(organizer, running_competition):
    team_a = running_competition.teams.get(group=1)
    routine = _routine(team_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN, execution=8250)
    content = organizer.get(reverse("competition:scores")).content.decode()
    assert "11.25" in content
    assert "nicht veröffentlicht" in content
    assert reverse("admin:competition_routine_change", args=[routine.pk]) in content

    complete_all(running_competition)
    post(organizer, "end_rotation", rotation=1)
    rows = organizer.get(reverse("competition:scores")).context["rows"]
    assert rows[0].published


def test_admin_header_links_to_the_control(organizer):
    content = organizer.get(reverse("admin:index")).content.decode()
    assert reverse("competition:control") in content
