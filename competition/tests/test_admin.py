"""Organizer setup in the admin (spec §2.3)."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from competition.models import JudgesPanel, PanelPairAssignment, Routine
from competition.rules import Gender
from competition.tests.conftest import make_competition, make_gymnast, make_panel_pair

pytestmark = pytest.mark.django_db

User = get_user_model()


@pytest.fixture
def organizer_client(client):
    organizer = User.objects.create_superuser("orga", password="geheim-123")
    client.force_login(organizer)
    return client


@pytest.mark.parametrize(
    "model", ["competition", "team", "judgespanel", "judgespanelpair", "routine"]
)
def test_admin_pages_load(organizer_client, ready_competition, model):
    assert organizer_client.get(reverse(f"admin:competition_{model}_changelist")).status_code == 200
    assert organizer_client.get(reverse(f"admin:competition_{model}_add")).status_code == 200


def test_competition_page_shows_readiness_and_routes(organizer_client, ready_competition):
    response = organizer_client.get(
        reverse("admin:competition_competition_change", args=[ready_competition.pk])
    )
    content = response.content.decode()
    assert "Startbereit" in content
    assert "Wege der Kampfrichterpaare" in content


def test_creating_a_judges_panel_creates_its_login(organizer_client):
    competition = make_competition()
    response = organizer_client.post(
        reverse("admin:competition_judgespanel_add"),
        {
            "competition": competition.pk,
            "name": "KG Boden w",
            "gender": Gender.WOMEN,
            "username": "boden-w-2027",
            "password": "Tablet-Passwort-1",
        },
    )
    assert response.status_code == 302, response.content.decode()
    panel = JudgesPanel.objects.get()
    assert panel.user.username == "boden-w-2027"
    assert panel.user.check_password("Tablet-Passwort-1")
    assert not panel.user.is_staff


def test_resetting_a_judges_panel_password(organizer_client):
    competition = make_competition()
    pair = make_panel_pair(competition)
    panel = pair.women_panel
    url = reverse("admin:competition_judgespanel_change", args=[panel.pk])
    data = {"competition": competition.pk, "name": panel.name, "gender": panel.gender,
            "username": panel.user.username, "password": ""}
    assert organizer_client.post(url, data).status_code == 302
    panel.user.refresh_from_db()
    assert panel.user.check_password("x")  # unchanged
    data["password"] = "Neues-Passwort-7"
    assert organizer_client.post(url, data).status_code == 302
    panel.user.refresh_from_db()
    assert panel.user.check_password("Neues-Passwort-7")


def _competition_form(competition, assignments):
    data = {
        "name": competition.name,
        "date": competition.date.isoformat(),
        "num_groups": competition.num_groups,
        "teams-TOTAL_FORMS": 0, "teams-INITIAL_FORMS": 0,
        "panel_pair_assignments-TOTAL_FORMS": len(assignments),
        "panel_pair_assignments-INITIAL_FORMS": 0,
    }
    for index, (apparatus_pair, panel_pair) in enumerate(assignments):
        data[f"panel_pair_assignments-{index}-apparatus_pair"] = apparatus_pair
        data[f"panel_pair_assignments-{index}-panel_pair"] = panel_pair.pk
    return data


def test_assignment_of_concurrent_pairs_to_one_panel_pair_is_rejected(organizer_client):
    competition = make_competition(num_groups=2)
    first = make_panel_pair(competition)
    url = reverse("admin:competition_competition_change", args=[competition.pk])
    response = organizer_client.post(url, _competition_form(competition, [(1, first), (2, first)]))
    assert response.status_code == 200  # form shown again with the error
    assert "im selben Durchgang" in response.content.decode()
    assert not PanelPairAssignment.objects.exists()

    response = organizer_client.post(url, _competition_form(competition, [(1, first), (3, first)]))
    assert response.status_code == 302
    assert PanelPairAssignment.objects.count() == 2


def test_routine_scores_are_entered_as_points(organizer_client, ready_competition):
    gymnast = make_gymnast(ready_competition.teams.first())
    response = organizer_client.post(
        reverse("admin:competition_routine_add"),
        {"gymnast": gymnast.pk, "apparatus": "FX_W", "difficulty": "3,4", "execution": "8.25", "neutral": "0,1"},
    )
    assert response.status_code == 302, response.content.decode()
    routine = Routine.objects.get()
    assert (routine.difficulty, routine.execution, routine.neutral, routine.total) == (3400, 8250, 100, 11550)
