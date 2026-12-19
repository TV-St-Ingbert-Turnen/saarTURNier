"""Judges panel tablet: login, what the panel sees, and what it may do (spec §2.2, §6, §10)."""

from __future__ import annotations

import json
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from competition import services
from competition.models import Competition, JudgesPanel, Routine
from competition.rules import Apparatus, CompetitionState, Gender
from competition.tests.conftest import add_judges, make_gymnast

pytestmark = pytest.mark.django_db

User = get_user_model()


def panel_for(competition: Competition, pair_number: int, gender: Gender) -> JudgesPanel:
    return competition.judges_panels.get(pair_number=pair_number, gender=gender)


@pytest.fixture
def floor_women(running_competition):
    """2 groups, rotation 1: panel pair 1 judges floor; group 1 is there."""
    return panel_for(running_competition, 1, Gender.WOMEN)


@pytest.fixture
def judge(client, floor_women):
    client.force_login(floor_women.user)
    return client


def submit(client, **data):
    data = {"op": "save", "id": str(uuid.uuid4()), "apparatus": "FX_W", "rotation": 1,
            "d": "3,4", "e": "8.25", "nd": ""} | data
    response = client.post(reverse("competition:judge_submit"), json.dumps(data), content_type="application/json")
    return response, response.json()


def gymnast_on_floor(competition, gender=Gender.WOMEN):
    return make_gymnast(competition.teams.get(group=1), gender)


# --- Login (§2.2) --------------------------------------------------------------------


def login(client, username, password):
    return client.post(reverse("competition:judge_login"), {"username": username, "password": password})


def test_judges_panel_logs_in_with_printed_credentials(client, running_competition):
    panel, password = services.new_passwords([panel_for(running_competition, 1, Gender.WOMEN)])[0]
    response = login(client, panel.user.username, password)
    assert response.status_code == 302
    assert response["Location"] == reverse("competition:tablet")


def test_organizers_cannot_use_the_judge_login(client, running_competition):
    User.objects.create_user("orga", password="geheim-123", is_staff=True)
    response = login(client, "orga", "geheim-123")
    assert "kein Login eines Kampfgerichts" in response.content.decode()


def test_logins_of_archived_competitions_no_longer_work(client, running_competition):
    panel, password = services.new_passwords([panel_for(running_competition, 1, Gender.WOMEN)])[0]
    Competition.objects.filter(pk=running_competition.pk).update(state=CompetitionState.ARCHIVED)
    response = login(client, panel.user.username, password)
    assert "abgeschlossenen Wettkampf" in response.content.decode()


def test_a_session_ends_when_the_competition_is_archived(judge, running_competition):
    Competition.objects.filter(pk=running_competition.pk).update(state=CompetitionState.ARCHIVED)
    response = judge.get(reverse("competition:tablet"))
    assert response.status_code == 302
    assert reverse("competition:judge_login") in response["Location"]
    assert judge.get(reverse("competition:tablet")).status_code == 302  # logged out


def test_a_wrong_password_is_named_as_such(client, running_competition):
    panel = panel_for(running_competition, 1, Gender.WOMEN)
    content = login(client, panel.user.username, "falsch").content.decode()
    assert "Benutzername oder Passwort stimmt nicht" in content
    # Generated logins are typed on a tablet keyboard: no autocorrect, and the password can be shown.
    assert 'autocorrect="off" spellcheck="false"' in content and "Passwort anzeigen" in content


def test_visitors_and_organizers_are_sent_to_the_judge_login(client, running_competition):
    assert reverse("competition:judge_login") in client.get(reverse("competition:tablet"))["Location"]
    client.force_login(User.objects.create_user("orga", password="x", is_staff=True))
    assert reverse("competition:judge_login") in client.get(reverse("competition:tablet"))["Location"]


def test_background_requests_get_401_instead_of_the_login_page(client, running_competition):
    response = client.get(reverse("competition:tablet"), headers={"HX-Request": "true"})
    assert response.status_code == 401
    response, data = submit(client, gymnast=1)
    assert response.status_code == 401


# --- What the panel sees -----------------------------------------------------------------


def test_tablet_shows_the_apparatus_teams_and_gymnasts_of_the_panels_gender(judge, running_competition):
    team = running_competition.teams.get(group=1)
    eva = make_gymnast(team, Gender.WOMEN, name="Eva")
    make_gymnast(team, Gender.MEN, name="Max")
    make_gymnast(running_competition.teams.get(group=2), Gender.WOMEN, name="Ida")
    response = judge.get(reverse("competition:tablet"))
    view = response.context["view"]
    assert view.apparatus == Apparatus.FLOOR_WOMEN and view.rotation == 1 and view.editable
    assert [t.name for t in view.teams] == [team.name]
    assert [g.name for g in view.teams[0].gymnasts] == ["Eva"]
    content = response.content.decode()
    assert f'data-gymnast="{eva.pk}"' in content
    assert f'id="gymnast-{eva.pk}"' in content  # a fixed id keeps the keyboard focus across refreshes
    assert "0 von 3 Übungen" in content
    # The poll also runs while the entry dialog is open, so the tablet never looks offline then;
    # tablet.js only skips the swap. "refresh" comes from tablet.js once the queue is sent.
    assert 'hx-trigger="every 4s, refresh"' in content
    # Completing is outlined, apart from "Speichern", and says why it may be blocked.
    assert 'id="complete-button" class="big outline"' in content
    assert "sobald alle Wertungen gesendet sind" in content
    # "–" is spoken as text; questions come in the tablet's own dialog (large buttons);
    # tablet.js names apparatus and group when a new rotation starts.
    assert '–<span class="visually-hidden"> (noch keine Wertung)</span>' in content
    assert '<dialog id="ask"' in content and 'id="rotation-notice"' in content
    assert 'data-label="Boden (weiblich)" data-group="1"' in content
    # Unsent scores are listed below the teams, so the gymnast buttons never move.
    assert content.index('data-gymnast="') < content.index('id="outbox"') < content.index('id="complete-form"')


def test_tablet_before_the_start(client, ready_competition):
    client.force_login(panel_for(ready_competition, 1, Gender.WOMEN).user)
    assert "noch nicht begonnen" in client.get(reverse("competition:tablet")).content.decode()


def test_tablet_of_an_idle_panel(client, ready_competition):
    ready_competition.num_groups = 3
    ready_competition.save()
    services.sync_judges_panels(ready_competition)
    add_judges(ready_competition)
    services.start_competition(ready_competition)
    client.force_login(panel_for(ready_competition, 4, Gender.MEN).user)  # beam / parallel bars idle in rotation 1
    content = client.get(reverse("competition:tablet")).content.decode()
    assert "Pause" in content
    assert "Durchgang 2: Barren" in content
    assert content.count('id="outbox"') == 1


def test_gymnasts_are_blocked_when_the_team_reached_the_limit(judge, running_competition):
    for _ in range(3):
        _, data = submit(judge, gymnast=gymnast_on_floor(running_competition).pk)
        assert data["ok"]
    fourth = gymnast_on_floor(running_competition)
    view = judge.get(reverse("competition:tablet")).context["view"]
    entry = next(g for g in view.teams[0].gymnasts if g.id == fourth.pk)
    assert entry.blocked


# --- Saving scores ------------------------------------------------------------------------


def test_a_score_is_saved_and_resending_it_changes_nothing(judge, running_competition):
    gymnast = gymnast_on_floor(running_competition)
    routine_id = str(uuid.uuid4())
    response, data = submit(judge, gymnast=gymnast.pk, id=routine_id)
    assert response.status_code == 200 and data["total"] == "11.65"
    submit(judge, gymnast=gymnast.pk, id=routine_id)
    routine = Routine.objects.get()
    assert str(routine.pk) == routine_id and routine.total == 11650


def test_empty_values_count_as_zero(judge, running_competition):
    """D, E and neutral deductions may all be 0, so one entered value is enough (§5.1)."""
    gymnast = gymnast_on_floor(running_competition)
    response, data = submit(judge, gymnast=gymnast.pk, d="", e="8,5", nd="")
    assert response.status_code == 200 and data["total"] == "8.50"
    routine = Routine.objects.get()
    assert (routine.difficulty, routine.execution, routine.neutral) == (0, 8500, 0)


def test_the_tablet_shows_scores_with_a_decimal_comma(judge, running_competition):
    """Judges type commas, so the tablet shows them too; the server accepts both (§5.1)."""
    gymnast = gymnast_on_floor(running_competition)
    submit(judge, gymnast=gymnast.pk, d="3.4", e="8,25", nd="0,5")
    content = judge.get(reverse("competition:tablet")).content.decode()
    assert 'data-d="3,40" data-e="8,25" data-nd="0,50"' in content
    assert '<span class="score">11,15</span>' in content


def test_a_second_submission_for_the_same_gymnast_updates_the_routine(judge, running_competition):
    """E.g. the tablet was reloaded offline and the score entered again with a new id."""
    gymnast = gymnast_on_floor(running_competition)
    submit(judge, gymnast=gymnast.pk)
    submit(judge, gymnast=gymnast.pk, e="9")
    assert Routine.objects.get().execution == 9000


def test_deleting_a_routine_twice_is_harmless(judge, running_competition):
    gymnast = gymnast_on_floor(running_competition)
    submit(judge, gymnast=gymnast.pk)
    for _ in range(2):
        response, data = submit(judge, op="delete", gymnast=gymnast.pk)
        assert data == {"ok": True}
    assert not Routine.objects.exists()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"apparatus": "FX_M"}, "wertet in Durchgang 1 nicht"),  # the men's panel's apparatus
        ({"apparatus": "VT_W"}, "wertet in Durchgang 1 nicht"),  # another pair
        ({"rotation": 2}, "nicht mehr aktiv"),  # stale page
        ({"e": "10.5"}, "zwischen 0 und 10"),
        ({"d": "", "e": " ", "nd": ""}, "mindestens einen Wert"),
        ({"d": "3.123"}, "Nachkommastellen"),
    ],
)
def test_invalid_submissions_are_rejected(judge, running_competition, change, message):
    gymnast = gymnast_on_floor(running_competition)
    response, data = submit(judge, gymnast=gymnast.pk, **change)
    assert response.status_code == 422
    assert message in data["error"]
    assert not Routine.objects.exists()


def test_gymnasts_of_another_group_or_gender_are_rejected(judge, running_competition):
    other_group = make_gymnast(running_competition.teams.get(group=2), Gender.WOMEN)
    response, data = submit(judge, gymnast=other_group.pk)
    assert response.status_code == 422 and "turnt in diesem Durchgang nicht" in data["error"]
    man = gymnast_on_floor(running_competition, Gender.MEN)
    response, data = submit(judge, gymnast=man.pk)
    assert response.status_code == 422 and "nur für Geschlecht „weiblich“" in data["error"]


def test_the_fourth_routine_is_rejected(judge, running_competition):
    for _ in range(3):
        submit(judge, gymnast=gymnast_on_floor(running_competition).pk)
    response, data = submit(judge, gymnast=gymnast_on_floor(running_competition).pk)
    assert response.status_code == 422 and "bereits 3 Übungen" in data["error"]


def test_score_errors_are_readable_and_reported_once(judge, running_competition):
    response, data = submit(judge, gymnast=gymnast_on_floor(running_competition).pk, e="10.5", d="-1")
    assert data["error"] == "D darf nicht negativ sein. E muss zwischen 0 und 10 liegen."
    for _ in range(3):
        submit(judge, gymnast=gymnast_on_floor(running_competition).pk)
    # A 4th routine with an invalid score: both problems, in words (not a database constraint name).
    response, data = submit(judge, gymnast=gymnast_on_floor(running_competition).pk, e="10.5")
    assert data["error"] == "Die Mannschaft hat an Boden (weiblich) bereits 3 Übungen. E muss zwischen 0 und 10 liegen."


def test_a_used_routine_id_cannot_take_over_another_routine(judge, running_competition):
    first = gymnast_on_floor(running_competition)
    _, data = submit(judge, gymnast=first.pk)
    response, data = submit(judge, gymnast=gymnast_on_floor(running_competition).pk, id=data["id"])
    assert response.status_code == 422
    assert Routine.objects.get().gymnast == first


def test_malformed_submissions_are_rejected(judge, running_competition):
    response = judge.post(reverse("competition:judge_submit"), "{", content_type="application/json")
    assert response.status_code == 400
    response, _ = submit(judge, gymnast="abc")
    assert response.status_code == 400
    response, _ = submit(judge, gymnast=gymnast_on_floor(running_competition).pk, id="kaputt")
    assert response.status_code == 400


# --- Completing the apparatus (§6.1) -----------------------------------------------------


def complete(client, apparatus="FX_W", rotation=1):
    return client.post(
        reverse("competition:judge_complete"), {"apparatus": apparatus, "rotation": rotation}, follow=True
    )


def messages_of(response):
    return [str(m) for m in response.context["messages"]]


def test_completing_the_apparatus_locks_it_for_the_panel(judge, running_competition):
    gymnast = gymnast_on_floor(running_competition)
    response = complete(judge)
    assert "ist abgeschlossen" in messages_of(response)[0]
    running_competition.refresh_from_db()
    assert running_competition.completed_apparatus == ["FX_W"]
    response, data = submit(judge, gymnast=gymnast.pk)
    assert response.status_code == 422 and "Nur die Wettkampfleitung" in data["error"]
    assert "Änderungen sind nur noch durch die Wettkampfleitung" in judge.get(reverse("competition:tablet")).content.decode()


def test_a_panel_cannot_complete_another_apparatus(judge, running_competition):
    response = complete(judge, apparatus="FX_M")
    assert "wertet in Durchgang 1 nicht" in messages_of(response)[0]
    running_competition.refresh_from_db()
    assert running_competition.completed_apparatus == []


def test_after_the_rotation_ends_the_panel_moves_on(judge, running_competition, floor_women):
    competition = running_competition
    for apparatus in (Apparatus.FLOOR_WOMEN, Apparatus.FLOOR_MEN, Apparatus.VAULT_WOMEN, Apparatus.VAULT_MEN):
        competition = services.complete_apparatus(competition, apparatus)
    services.end_rotation(competition)
    view = judge.get(reverse("competition:tablet")).context["view"]
    assert view.rotation == 2 and view.apparatus == Apparatus.UNEVEN_BARS  # 2 groups: floor, then bars
    gymnast = gymnast_on_floor(running_competition)
    response, data = submit(judge, gymnast=gymnast.pk)  # a score for rotation 1, sent too late
    assert response.status_code == 422


# --- Completing, next assignment, tablet status, QR login -------------------------------


def test_completion_question_knows_the_number_of_routines(judge, running_competition):
    for _ in range(2):
        assert submit(judge, gymnast=gymnast_on_floor(running_competition).pk)[0].status_code == 200
    response = judge.get(reverse("competition:tablet"))
    assert response.context["view"].routines == 2
    assert 'data-label="Boden (weiblich)" data-routines="2"' in response.content.decode()


def test_the_tablet_names_the_next_assignment(judge, floor_women, running_competition):
    view = judge.get(reverse("competition:tablet")).context["view"]
    # 2 groups: panel pair 1 judges floor now, then the bars of group 2 in rotation 2
    assert (view.next_step.rotation, view.next_step.apparatus, view.next_step.group) == (
        2, Apparatus.UNEVEN_BARS, 2
    )
    services.judge_complete_apparatus(floor_women, Apparatus.FLOOR_WOMEN, 1)
    content = judge.get(reverse("competition:tablet")).content.decode()
    assert "Nächster Einsatz: <strong>Durchgang 2 · Stufenbarren</strong> (Riege 2)" in content


def test_the_next_assignment_is_shown_before_the_start(client, ready_competition):
    client.force_login(panel_for(ready_competition, 1, Gender.WOMEN).user)
    content = client.get(reverse("competition:tablet")).content.decode()
    assert "Nächster Einsatz: <strong>Durchgang 1 · Boden (weiblich)</strong> (Riege 1)" in content


def test_every_refresh_reports_the_tablet_and_its_unsent_scores(judge, floor_women):
    assert floor_women.tablet_seen is None
    judge.get(reverse("competition:tablet"), {"unsent": "3"}, HTTP_HX_REQUEST="true")
    floor_women.refresh_from_db()
    assert floor_women.tablet_seen is not None and floor_women.tablet_unsent == 3
    judge.get(reverse("competition:tablet"), {"unsent": "0"}, HTTP_HX_REQUEST="true")
    floor_women.refresh_from_db()
    assert floor_women.tablet_unsent == 0
    assert "hx-vals='js:{unsent:" in judge.get(reverse("competition:tablet")).content.decode()


def test_the_qr_code_logs_a_tablet_in_with_one_tap(client, running_competition):
    from competition.judge_views import qr_token

    panel, _ = services.new_passwords([panel_for(running_competition, 1, Gender.WOMEN)])[0]
    url = reverse("competition:judge_qr", args=[qr_token(panel.user)])
    response = client.get(url)  # opening the link alone does not log in
    assert "<h1>Kampfgericht 1 (weiblich): Boden, Stufenbarren</h1>" in response.content.decode()
    assert client.get(reverse("competition:tablet")).status_code == 302
    assert client.post(url)["Location"] == reverse("competition:tablet")
    assert client.get(reverse("competition:tablet")).status_code == 200


def test_new_passwords_invalidate_old_qr_codes(client, running_competition):
    from competition.judge_views import qr_token

    panel, _ = services.new_passwords([panel_for(running_competition, 1, Gender.WOMEN)])[0]
    url = reverse("competition:judge_qr", args=[qr_token(panel.user)])
    services.new_passwords([panel])
    assert "gilt nicht mehr" in client.post(url).content.decode()
    assert "gilt nicht mehr" in client.get(reverse("competition:judge_qr", args=["kaputt"])).content.decode()
    assert client.get(reverse("competition:tablet")).status_code == 302
