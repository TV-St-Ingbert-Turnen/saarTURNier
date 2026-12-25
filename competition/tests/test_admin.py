"""Organizer setup in the admin (spec §2.3)."""

from __future__ import annotations

import re
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from competition import services
from competition.models import Competition, JudgesPanel, Routine, Team
from competition.rules import Apparatus, CompetitionState, Gender
from competition.tests.conftest import make_competition, make_gymnast

pytestmark = pytest.mark.django_db

User = get_user_model()


@pytest.fixture
def organizer_client(client):
    organizer = User.objects.create_superuser("orga", password="geheim-123")
    client.force_login(organizer)
    return client


def form_data(client, url: str) -> dict:
    """The POST data of an admin change form as rendered, including all inlines."""
    response = client.get(url)
    forms = [response.context["adminform"].form]
    data = {}
    for inline in response.context["inline_admin_formsets"]:
        management = inline.formset.management_form
        data.update({management.add_prefix(name): management[name].value() for name in management.fields})
        forms.extend(inline.formset.forms)
    for form in forms:
        for name in form.fields:
            value = form[name].value()
            if value not in (None, False):
                data[form.add_prefix(name)] = value
    return data


@pytest.mark.parametrize("model", ["competition", "team", "judgespanel", "routine"])
def test_admin_list_pages_load(organizer_client, ready_competition, model):
    response = organizer_client.get(reverse(f"admin:competition_{model}_changelist"))
    assert response.status_code == 200
    # Django's German translation lacks the "Run" of the actions button (templates/admin/*/actions.html).
    assert ">Run<" not in response.content.decode()


def test_admin_labels_are_german(organizer_client, ready_competition):
    content = organizer_client.get(reverse("admin:competition_judgespanel_changelist")).content.decode()
    assert "Nach Geschlecht" in content and "Wertet" not in content
    content = organizer_client.get(reverse("admin:accounts_user_changelist")).content.decode()
    assert ">Ausführen<" in content and ">Run<" not in content


def test_admin_add_pages_load(organizer_client, ready_competition):
    assert organizer_client.get(reverse("admin:competition_team_add")).status_code == 200


def test_add_and_bulk_delete_are_offered_only_where_they_can_succeed(organizer_client, ready_competition):
    """No dead ends (§1, §4.1): a second competition, teams after the start, deleting started ones."""
    competition_add = reverse("admin:competition_competition_add")
    assert organizer_client.get(competition_add).status_code == 403  # one competition at a time
    teams = reverse("admin:competition_team_changelist")
    assert "delete_selected" in organizer_client.get(teams).content.decode()
    services.start_competition(ready_competition)
    assert organizer_client.get(reverse("admin:competition_team_add")).status_code == 403
    content = organizer_client.get(teams).content.decode()
    assert "delete_selected" not in content and reverse("admin:competition_team_add") not in content
    team = ready_competition.teams.first()
    response = organizer_client.post(teams, {"action": "delete_selected", "_selected_action": [team.pk], "post": "yes"})
    assert response.status_code != 302 or Team.objects.filter(pk=team.pk).exists()
    assert Team.objects.filter(pk=team.pk).exists()
    Competition.objects.filter(pk=ready_competition.pk).update(state=CompetitionState.ARCHIVED)
    assert organizer_client.get(competition_add).status_code == 200


def test_the_admin_home_names_the_current_competition(organizer_client, ready_competition):
    content = organizer_client.get(reverse("admin:index")).content.decode()
    assert "Aktueller Wettkampf" in content and ready_competition.name in content
    assert reverse("competition:control") in content and "Neueste Aktionen" not in content


def test_routine_list_filters_by_the_teams_of_the_chosen_competition(organizer_client, ready_competition):
    other = Competition.objects.create(name="Alt", date="2020-01-01", num_groups=1, state=CompetitionState.ARCHIVED)
    Team.objects.create(competition=other, name="Nur im Archiv", group=1)
    url = reverse("admin:competition_routine_changelist")
    content = organizer_client.get(url).content.decode()
    assert ready_competition.teams.first().name in content and "Nur im Archiv" not in content
    assert "Nur im Archiv" in organizer_client.get(f"{url}?competition={other.pk}").content.decode()


def test_routine_form_shows_read_only_values_as_text_and_the_routine_limit(organizer_client, running_competition):
    content = organizer_client.get(reverse("admin:competition_routine_add")).content.decode()
    assert '<output name="total" id="id_total" class="readonly-value">' in content
    assert 'data-counts="{}"' in content and 'data-max="3"' in content
    # On the select itself, not on the admin's wrapper around it (routine_form.js reads them there).
    assert re.search(r'<select name="gymnast"[^>]*data-genders=', content)
    assert re.search(r'<select name="gymnast"[^>]*data-teams=', content)


def test_competition_page_shows_readiness_and_panels(organizer_client, ready_competition):
    response = organizer_client.get(
        reverse("admin:competition_competition_change", args=[ready_competition.pk])
    )
    content = response.content.decode()
    assert "Startbereit" in content
    assert "Kampfgericht 1 (männlich): Boden, Reck" in content


def test_creating_a_competition_creates_its_judges_panels(organizer_client):
    url = reverse("admin:competition_competition_add")
    data = form_data(organizer_client, url) | {"name": "saarTURNier", "date": "2027-03-14", "num_groups": 4}
    response = organizer_client.post(url, data)
    assert response.status_code == 302, response.content.decode()
    assert JudgesPanel.objects.count() == 8


def test_changing_the_number_of_groups_adjusts_the_panels(organizer_client, ready_competition):
    url = reverse("admin:competition_competition_change", args=[ready_competition.pk])
    response = organizer_client.post(url, form_data(organizer_client, url) | {"num_groups": 1})
    assert response.status_code == 302, response.content.decode()
    assert JudgesPanel.objects.count() == 2
    assert set(ready_competition.teams.values_list("group", flat=True)) == {1}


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
    assert "http://testserver/kampfgericht/anmelden/" in content
    for panel, password in credentials:
        assert re.fullmatch(f"[{services.PASSWORD_ALPHABET}]{{{services.PASSWORD_LENGTH}}}", password)
        assert password in content
        assert panel.user.username in content
        panel.user.refresh_from_db()
        assert panel.user.check_password(password)



def test_new_passwords_during_the_competition_warn_that_tablets_are_logged_out(organizer_client, running_competition):
    change_url = reverse("admin:competition_competition_change", args=[running_competition.pk])
    assert "Zugangsdaten neu drucken (meldet alle Tablets ab)" in organizer_client.get(change_url).content.decode()
    url = reverse("admin:competition_competition_credentials", args=[running_competition.pk])
    content = organizer_client.get(url).content.decode()
    assert "Der Wettkampf läuft." in content
    assert "Die Tablets aller 4 Kampfgerichte werden sofort abgemeldet" in content
    assert 'value="Trotzdem neue Passwörter erzeugen"' in content


def test_no_running_warning_before_the_start(organizer_client, ready_competition):
    url = reverse("admin:competition_competition_credentials", args=[ready_competition.pk])
    assert "Der Wettkampf läuft." not in organizer_client.get(url).content.decode()

def test_competition_page_prints_credentials_below_its_panels(organizer_client, ready_competition):
    change_url = reverse("admin:competition_competition_change", args=[ready_competition.pk])
    url = reverse("admin:competition_competition_credentials", args=[ready_competition.pk])
    content = organizer_client.get(change_url).content.decode()
    assert content.index("Kampfrichter/innen") < content.rindex(url)  # also in the start checklist

    response = organizer_client.get(url)
    assert "werden abgemeldet" in response.content.decode()
    assert f'href="{change_url}"' in response.content.decode()
    assert not JudgesPanel.objects.first().user.has_usable_password()

    response = organizer_client.post(url, {"confirm": "yes"})
    credentials = response.context["credentials"]
    assert len(credentials) == 4
    for panel, password in credentials:
        panel.user.refresh_from_db()
        assert panel.user.check_password(password)


def test_archived_competition_offers_no_credentials(organizer_client, ready_competition):
    type(ready_competition).objects.filter(pk=ready_competition.pk).update(state="ARCHIVED")
    url = reverse("admin:competition_competition_credentials", args=[ready_competition.pk])
    change_url = reverse("admin:competition_competition_change", args=[ready_competition.pk])
    assert url not in organizer_client.get(change_url).content.decode()
    assert organizer_client.post(url, {"confirm": "yes"}).status_code == 403


def test_routine_scores_are_entered_as_points(organizer_client, running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    response = organizer_client.post(
        reverse("admin:competition_routine_add"),
        {"gymnast": gymnast.pk, "apparatus": "FX_W", "difficulty": "3,4", "execution": "8.25", "neutral": "0,1"},
    )
    assert response.status_code == 302, response.content.decode()
    routine = Routine.objects.get()
    assert (routine.difficulty, routine.execution, routine.neutral, routine.total) == (3400, 8250, 100, 11550)


def test_routine_form_counts_empty_scores_as_zero_but_needs_one(organizer_client, running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    url = reverse("admin:competition_routine_add")
    data = {"gymnast": gymnast.pk, "apparatus": "FX_W", "difficulty": "", "execution": "", "neutral": ""}
    response = organizer_client.post(url, data)
    assert response.status_code == 200 and "mindestens einen Wert" in response.content.decode()
    assert organizer_client.post(url, data | {"execution": "9"}).status_code == 302
    routine = Routine.objects.get()
    assert (routine.difficulty, routine.execution, routine.neutral) == (0, 9000, 0)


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


def test_competition_page_lists_panels_and_links_teams(organizer_client, ready_competition):
    url = reverse("admin:competition_competition_change", args=[ready_competition.pk])
    content = organizer_client.get(url).content.decode()
    for panel in ready_competition.judges_panels.all():
        assert panel.label in content  # judge names are edited in place; no link per panel
    assert reverse("admin:competition_judgespanel_changelist") in content
    for team in ready_competition.teams.all():
        assert reverse("admin:competition_team_change", args=[team.pk]) in content


def test_team_links_stay_editable_while_running(organizer_client, ready_competition):
    """Team members can be changed while running (§4.1), so the team link says "Ändern"."""
    services.start_competition(ready_competition)
    url = reverse("admin:competition_competition_change", args=[ready_competition.pk])
    response = organizer_client.get(url)
    teams = next(i for i in response.context["inline_admin_formsets"] if i.formset.model is Team)
    assert teams.has_change_permission
    assert not teams.has_add_permission
    # Saving the running competition's page keeps teams unchanged.
    assert organizer_client.post(url, form_data(organizer_client, url)).status_code == 302


def test_number_of_groups_reads_as_german(organizer_client, ready_competition):
    content = organizer_client.get(reverse("admin:competition_competition_changelist")).content.decode()
    assert "2 Riegen" in content
    url = reverse("admin:competition_competition_change", args=[ready_competition.pk])
    content = organizer_client.get(url).content.decode()
    assert ">1 Riege<" in content
    assert ">Riege 2<" in content  # a team's own group


# --- Routines from the team pages, moving team members ---------------------------


def test_routines_can_only_be_added_while_running(organizer_client, ready_competition):
    url = reverse("admin:competition_routine_add")
    assert organizer_client.get(url).status_code == 403
    services.start_competition(ready_competition)
    assert organizer_client.get(url).status_code == 200


def test_team_and_member_rows_link_to_adding_a_routine(organizer_client, running_competition):
    team = running_competition.teams.first()
    gymnast = make_gymnast(team)
    content = organizer_client.get(
        reverse("admin:competition_competition_change", args=[running_competition.pk])
    ).content.decode()
    assert f"/admin/competition/routine/add/?team={team.pk}" in content
    content = organizer_client.get(reverse("admin:competition_team_change", args=[team.pk])).content.decode()
    assert f"/admin/competition/routine/add/?gymnast={gymnast.pk}" in content


def test_no_routine_links_during_setup(organizer_client, ready_competition):
    team = ready_competition.teams.first()
    make_gymnast(team)
    content = organizer_client.get(reverse("admin:competition_team_change", args=[team.pk])).content.decode()
    assert "Übung erfassen" not in content


def test_routine_form_opens_with_competition_team_and_gymnast(organizer_client, running_competition):
    team, other_team = running_competition.teams.order_by("name")
    gymnast = make_gymnast(team, Gender.MEN)
    make_gymnast(team, Gender.WOMEN)
    other = make_gymnast(other_team)
    url = reverse("admin:competition_routine_add")

    form = organizer_client.get(f"{url}?gymnast={gymnast.pk}").context["adminform"].form
    assert form.initial["gymnast"] == str(gymnast.pk)
    assert form.initial["team_info"] == team.name
    assert form.initial["competition_info"] == str(running_competition)
    assert other not in form.fields["gymnast"].queryset

    form = organizer_client.get(f"{url}?team={other_team.pk}").context["adminform"].form
    assert list(form.fields["gymnast"].queryset) == [other]
    assert form.initial["team_info"] == other_team.name


def test_routine_form_groups_gymnasts_by_team_and_includes_the_live_total(organizer_client, running_competition):
    for team in running_competition.teams.all():
        make_gymnast(team)
    content = organizer_client.get(reverse("admin:competition_routine_add")).content.decode()
    for team in running_competition.teams.all():
        assert f'<optgroup label="{team.name}">' in content
    assert "competition/routine_form.js" in content
    assert 'name="total"' in content
    assert "data-genders" in content


def test_saving_a_routine_from_a_team_returns_to_the_team(organizer_client, running_competition):
    team = running_competition.teams.first()
    gymnast = make_gymnast(team)
    response = organizer_client.post(
        reverse("admin:competition_routine_add") + f"?gymnast={gymnast.pk}",
        {"gymnast": gymnast.pk, "apparatus": "FX_W", "difficulty": "3", "execution": "8", "neutral": "0"},
    )
    assert response.status_code == 302
    assert response["Location"] == reverse("admin:competition_team_change", args=[team.pk])


def test_editing_a_routine_shows_its_total(organizer_client, running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    routine = services.save_routine(
        routine_id=uuid.uuid4(), gymnast=gymnast, apparatus=Apparatus.FLOOR_WOMEN,
        difficulty=3400, execution=8250, neutral=100,
    )
    form = organizer_client.get(
        reverse("admin:competition_routine_change", args=[routine.pk])
    ).context["adminform"].form
    assert form.initial["total"] == "11.55"
    assert form.initial["difficulty"] == "3.40"


def test_new_team_member_rows_show_their_own_team(organizer_client, ready_competition):
    first, second = ready_competition.teams.order_by("name")
    response = organizer_client.get(reverse("admin:competition_team_change", args=[second.pk]))
    new_row = response.context["inline_admin_formsets"][0].formset.empty_form
    assert new_row["move_to"].value() == second.pk  # not the first team of the list
    assert new_row.fields["move_to"].disabled


def test_moving_a_team_member_on_the_team_page(organizer_client, ready_competition):
    first, second = ready_competition.teams.order_by("name")
    gymnast = make_gymnast(first)
    url = reverse("admin:competition_team_change", args=[first.pk])
    data = form_data(organizer_client, url)
    data["gymnasts-0-move_to"] = second.pk
    response = organizer_client.post(url, data)
    assert response.status_code == 302, response.content.decode()
    gymnast.refresh_from_db()
    assert gymnast.team == second


def test_admin_uses_the_saarturnier_look_without_groups(organizer_client):
    content = organizer_client.get(reverse("admin:index")).content.decode()
    assert "competition/logo.svg" in content
    assert reverse("competition:control") in content and f'href="{reverse("competition:public_index")}"' in content
    # Django's dark mode and theme switch, with the saarTURNier palette in both themes
    assert "dark_mode.css" in content and "theme-toggle" in content
    assert 'html[data-theme="dark"]' in content and "--link-fg: #f9a65c" in content
    assert "Gruppen" not in content  # permission groups are not used


# --- Setup aids -------------------------------------------------------------------


def _panel_forms(response):
    return next(f for f in response.context["inline_admin_formsets"] if f.formset.model is JudgesPanel).formset


def _post_judges(client, competition, names: list[list[str]]):
    """Submit the competition page with the given judge names per panel, in panel order."""
    url = reverse("admin:competition_competition_change", args=[competition.pk])
    response = client.get(url)
    data = {"name": competition.name, "date": str(competition.date), "num_groups": competition.num_groups}
    for formset in response.context["inline_admin_formsets"]:
        fs = formset.formset
        data.update({f"{fs.prefix}-{k}": v for k, v in fs.management_form.initial.items()})
        for i, form in enumerate(fs.forms):
            data[f"{fs.prefix}-{i}-id"] = form.instance.pk
            data[f"{fs.prefix}-{i}-competition"] = competition.pk
            if fs.model is JudgesPanel:
                data[f"{fs.prefix}-{i}-judges"] = names[i]
            else:
                data[f"{fs.prefix}-{i}-name"] = form.instance.name
                data[f"{fs.prefix}-{i}-group"] = form.instance.group or ""
    return client.post(url, data)


def test_judge_names_are_entered_on_the_competition_page(organizer_client, ready_competition):
    panels = list(ready_competition.judges_panels.all())
    names = [["Anna", " Bert ", ""], ["Carla"], ["Dora"], ["Emil"]][: len(panels)]  # one field per name
    response = _post_judges(organizer_client, ready_competition, names)
    assert response.status_code == 302, response.context and response.context["errors"]
    assert [[j.name for j in p.judges.all()] for p in ready_competition.judges_panels.all()] == [
        ["Anna", "Bert"], ["Carla"], ["Dora"], ["Emil"]
    ][: len(panels)]
    _post_judges(organizer_client, ready_competition, [["Anna"]] + names[1:])
    assert [j.name for j in panels[0].judges.all()] == ["Anna"]
    content = organizer_client.get(reverse("admin:competition_competition_change", args=[ready_competition.pk])).content.decode()
    assert 'value="Anna" class="vTextField"' in content and "+ Kampfrichter/in" in content


def test_judge_names_cannot_be_emptied_after_the_start(organizer_client, running_competition):
    names = [[""] if i == 0 else [j.name for j in p.judges.all()]
             for i, p in enumerate(running_competition.judges_panels.all())]
    response = _post_judges(organizer_client, running_competition, names)
    assert response.status_code == 200
    assert "Mindestens eine Kampfrichterin oder ein Kampfrichter." in response.content.decode()


def test_team_rows_show_the_name_once_as_a_link(organizer_client, ready_competition):
    team = ready_competition.teams.get(name="TV A")
    url = reverse("admin:competition_competition_change", args=[ready_competition.pk])
    content = organizer_client.get(url).content.decode()
    team_url = reverse("admin:competition_team_change", args=[team.pk])
    assert f'<span class="linked-name"><a href="{team_url}"' in content
    assert 'name="teams-0-name" value="TV A" class="vTextField" maxlength="200" hidden' in content  # pencil reveals it
    services.start_competition(ready_competition)
    content = organizer_client.get(url).content.decode()
    assert f'<a href="{team_url}">TV A</a>' in content  # read-only while running, still a link


def test_team_page_offers_one_empty_row_and_lists_women_first(organizer_client, ready_competition):
    team = ready_competition.teams.get(name="TV A")
    make_gymnast(team, Gender.MEN, "Adam")
    make_gymnast(team, Gender.WOMEN, "Zoe")
    response = organizer_client.get(reverse("admin:competition_team_change", args=[team.pk]))
    formset = response.context["inline_admin_formsets"][0].formset
    assert [form.instance.name for form in formset.initial_forms] == ["Zoe", "Adam"]
    assert len(formset.extra_forms) == 1  # admin_inlines.js adds the next one once it is filled in
    content = response.content.decode()
    assert "no-row-titles gender-sections" in content  # admin_inlines.js adds the women/men header rows
    assert "Sichern und neu hinzufügen" not in content


def test_user_list_shows_organizers_only(organizer_client, ready_competition):
    content = organizer_client.get(reverse("admin:accounts_user_changelist")).content.decode()
    assert "orga" in content
    assert ready_competition.judges_panels.first().user.username not in content
