"""Organizer setup in the admin (spec §2.3)."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from competition import services
from competition.models import JudgesPanel, Routine, Team
from competition.tests.conftest import make_competition, make_gymnast

pytestmark = pytest.mark.django_db

User = get_user_model()


@pytest.fixture
def organizer_client(client):
    organizer = User.objects.create_superuser("orga", password="geheim-123")
    client.force_login(organizer)
    return client


@pytest.mark.parametrize("model", ["competition", "team", "judgespanel", "routine"])
def test_admin_list_pages_load(organizer_client, ready_competition, model):
    assert organizer_client.get(reverse(f"admin:competition_{model}_changelist")).status_code == 200


@pytest.mark.parametrize("model", ["competition", "team", "routine"])
def test_admin_add_pages_load(organizer_client, ready_competition, model):
    assert organizer_client.get(reverse(f"admin:competition_{model}_add")).status_code == 200


def test_competition_page_shows_readiness_and_panels(organizer_client, ready_competition):
    response = organizer_client.get(
        reverse("admin:competition_competition_change", args=[ready_competition.pk])
    )
    content = response.content.decode()
    assert "Startbereit" in content
    assert "Kampfgericht 1 Turner: Boden, Reck" in content


def test_creating_a_competition_creates_its_judges_panels(organizer_client):
    response = organizer_client.post(
        reverse("admin:competition_competition_add"),
        {"name": "saarTURNier", "date": "2027-03-14", "num_groups": 4,
         "teams-TOTAL_FORMS": 0, "teams-INITIAL_FORMS": 0},
    )
    assert response.status_code == 302, response.content.decode()
    assert JudgesPanel.objects.count() == 8


def test_changing_the_number_of_groups_adjusts_the_panels(organizer_client, ready_competition):
    response = organizer_client.post(
        reverse("admin:competition_competition_change", args=[ready_competition.pk]),
        {"name": ready_competition.name, "date": ready_competition.date.isoformat(), "num_groups": 1,
         "teams-TOTAL_FORMS": 0, "teams-INITIAL_FORMS": 0},
    )
    assert response.status_code == 302, response.content.decode()
    assert JudgesPanel.objects.count() == 2


def test_organizers_cannot_add_or_delete_judges_panels(organizer_client, ready_competition):
    panel = JudgesPanel.objects.first()
    assert organizer_client.get(reverse("admin:competition_judgespanel_add")).status_code == 403
    assert organizer_client.get(reverse("admin:competition_judgespanel_delete", args=[panel.pk])).status_code == 403


def _panel_form(judges):
    data = {"judges-TOTAL_FORMS": len(judges), "judges-INITIAL_FORMS": 0,
            "judges-MIN_NUM_FORMS": 1, "judges-MAX_NUM_FORMS": 1000}
    for index, name in enumerate(judges):
        data[f"judges-{index}-name"] = name
    return data


def test_a_judges_panel_needs_at_least_one_judge(organizer_client):
    competition = make_competition()
    services.sync_judges_panels(competition)
    panel = JudgesPanel.objects.first()
    url = reverse("admin:competition_judgespanel_change", args=[panel.pk])
    assert organizer_client.post(url, _panel_form([])).status_code == 200  # rejected
    assert organizer_client.post(url, _panel_form(["Erika", "Max"])).status_code == 302
    assert list(panel.judges.values_list("name", flat=True)) == ["Erika", "Max"]


def test_printing_credentials_asks_first_then_shows_working_passwords(organizer_client, ready_competition):
    url = reverse("admin:competition_competition_changelist")
    data = {"action": "print_credentials", "_selected_action": [ready_competition.pk]}
    response = organizer_client.post(url, data)
    assert "werden abgemeldet" in response.content.decode()
    assert not JudgesPanel.objects.first().user.has_usable_password()

    response = organizer_client.post(url, data | {"confirm": "yes"})
    assert "no-store" in response["Cache-Control"]
    credentials = response.context["credentials"]
    assert len(credentials) == 4
    content = response.content.decode()
    for panel, password in credentials:
        assert password in content
        assert panel.user.username in content
        panel.user.refresh_from_db()
        assert panel.user.check_password(password)


def test_routine_scores_are_entered_as_points(organizer_client, ready_competition):
    gymnast = make_gymnast(ready_competition.teams.first())
    response = organizer_client.post(
        reverse("admin:competition_routine_add"),
        {"gymnast": gymnast.pk, "apparatus": "FX_W", "difficulty": "3,4", "execution": "8.25", "neutral": "0,1"},
    )
    assert response.status_code == 302, response.content.decode()
    routine = Routine.objects.get()
    assert (routine.difficulty, routine.execution, routine.neutral, routine.total) == (3400, 8250, 100, 11550)


# --- Navigation: the competition is the central entity ---------------------------


def test_competition_comes_first_and_is_highlighted(organizer_client, ready_competition):
    response = organizer_client.get(reverse("admin:index"))
    apps = response.context["app_list"]
    assert apps[0]["app_label"] == "competition"
    assert [m["object_name"] for m in apps[0]["models"]] == ["Competition", "Team", "JudgesPanel", "Routine"]
    assert ".model-competition th a" in response.content.decode()


def test_competition_page_links_to_its_teams_panels_and_routines(organizer_client, ready_competition):
    url = reverse("admin:competition_competition_change", args=[ready_competition.pk])
    content = organizer_client.get(url).content.decode()
    assert f"/admin/competition/team/?competition={ready_competition.pk}" in content
    assert "Mannschaften (2)" in content
    assert "Kampfgerichte (4)" in content
    assert "Übungen (" not in content  # only once the competition has started

    services.start_competition(ready_competition)
    content = organizer_client.get(url).content.decode()
    assert f"/admin/competition/routine/?competition={ready_competition.pk}" in content
    assert "Übungen (0)" in content


def test_lists_are_filtered_by_competition(organizer_client, ready_competition):
    url = reverse("admin:competition_team_changelist")
    # The filter is shown even with a single competition.
    assert "Alle" in organizer_client.get(url).content.decode()

    ready_competition.state = "ARCHIVED"
    ready_competition.save()
    current = make_competition(date=ready_competition.date.replace(year=2028))
    services.sync_judges_panels(current)
    Team.objects.create(competition=current, name="TV Neu")

    def names(query=""):
        return sorted(t.name for t in organizer_client.get(url + query).context["cl"].queryset)

    assert names() == ["TV Neu"]  # default: the current competition
    assert names(f"?competition={ready_competition.pk}") == ["TV A", "TV B"]
    assert names("?competition=all") == ["TV A", "TV B", "TV Neu"]

    panels = organizer_client.get(reverse("admin:competition_judgespanel_changelist")).context["cl"].queryset
    assert {panel.competition_id for panel in panels} == {current.pk}
