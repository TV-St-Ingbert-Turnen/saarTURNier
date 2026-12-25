"""Organizer control: start, rotations, reopening, closing, score overview (spec §2.3, §7)."""

from __future__ import annotations

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from competition import services
from competition.models import Competition, Team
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


@pytest.mark.parametrize("name", ["control", "ranking", "scores", "best"])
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
    assert organizer.get(reverse("competition:complete_apparatus", args=["VT_M"])).status_code == 405


def test_judges_panels_cannot_use_the_organizer_completion(client, running_competition):
    client.force_login(running_competition.judges_panels.first().user)
    client.post(reverse("competition:complete_apparatus", args=["VT_M"]), {"rotation": 1})
    running_competition.refresh_from_db()
    assert running_competition.completed_apparatus == []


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
    assert women.panel == "Kampfgericht 1 (weiblich): Boden, Stufenbarren"
    content = response.content.decode()
    assert "1 von 3" in content
    assert "Wieder öffnen" in content
    assert not response.context["ready_to_end"]
    # Which apparatus keep the rotation from ending is on their cards, not in an extra line.
    assert "Noch offen" not in content
    assert 'id="apparatus-FX_W"' in content
    # The teams of each rotation group, linked to their team pages.
    assert [(group, [t.name for t in teams]) for group, teams in response.context["groups"]] == [
        (group, sorted(t.name for t in running_competition.teams.filter(group=group))) for group in (1, 2)
    ]
    assert reverse("admin:competition_team_change", args=[team.pk]) in content


def test_controls_keep_their_ids_so_the_focus_survives_the_refresh(organizer, running_competition):
    services.complete_apparatus(running_competition, Apparatus.FLOOR_MEN)
    content = organizer.get(reverse("competition:control")).content.decode()
    for control_id in ("end-rotation", "complete-FX_W", "reopen-FX_M"):
        assert f'id="{control_id}"' in content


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


def test_organizer_completes_an_apparatus_for_its_judges_panel(organizer, running_competition):
    content = organizer.get(reverse("competition:control")).content.decode()
    assert reverse("competition:complete_apparatus", args=["VT_M"]) in content
    response = post(organizer, "complete_apparatus", "VT_M", rotation=1)
    assert "abgeschlossen" in messages_of(response)[0]
    running_competition.refresh_from_db()
    assert running_competition.completed_apparatus == ["VT_M"]
    content = response.content.decode()
    assert reverse("competition:complete_apparatus", args=["VT_M"]) not in content
    assert reverse("competition:reopen_apparatus", args=["VT_M"]) in content
    # A second click finds the apparatus already completed.
    response = post(organizer, "complete_apparatus", "VT_M", rotation=1)
    assert "bereits abgeschlossen" in messages_of(response)[0]


def test_completing_on_a_stale_page_is_rejected(organizer, running_competition):
    complete_all(running_competition)
    post(organizer, "end_rotation", rotation=1)
    # Vault is in use in rotations 1 and 2; a page from rotation 1 must not complete it in rotation 2.
    response = post(organizer, "complete_apparatus", "VT_M", rotation=1)
    assert "nicht mehr aktiv" in messages_of(response)[0]
    running_competition.refresh_from_db()
    assert running_competition.completed_apparatus == []


def test_completing_an_idle_apparatus_is_rejected(organizer, running_competition):
    # With 2 groups, two apparatus pairs are idle in every rotation.
    idle = [a for a in Apparatus if running_competition.status.apparatus_state(1, a) is None]
    response = post(organizer, "complete_apparatus", idle[0].value, rotation=1)
    assert "nicht belegt" in messages_of(response)[0]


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
    assert response.context["final_pending"] and not response.context["ready_to_close"]
    assert "Endergebnis veröffentlichen" in response.content.decode()
    response = post(organizer, "close")
    assert "wenn das Endergebnis veröffentlicht ist" in messages_of(response)[0]
    response = post(organizer, "publish_final")
    assert "Endergebnis ist veröffentlicht" in messages_of(response)[0]
    assert response.context["ready_to_close"] and not response.context["final_pending"]
    response = post(organizer, "publish_final")  # a double click changes nothing
    assert "bereits veröffentlicht" in messages_of(response)[0]
    response = post(organizer, "close")
    assert "archiviert" in messages_of(response)[0]
    assert "Neuen Wettkampf anlegen" in response.content.decode()


def test_control_page_polls_every_two_seconds(organizer, running_competition):
    content = organizer.get(reverse("competition:control")).content.decode()
    assert 'hx-trigger="every 2s"' in content
    assert "competition/vendor/htmx.min.js" in content


# --- Score sheet --------------------------------------------------------------------


def _routine(team, gender, apparatus, execution=8000, gymnast=None):
    return services.save_routine(
        routine_id=uuid.uuid4(), gymnast=gymnast or make_gymnast(team, gender), apparatus=apparatus,
        difficulty=3000, execution=execution, neutral=0,
    )


def _cells(response, team):
    sheet = next(s for s in response.context["sheets"] if s.team == team)
    rows = [row for section in sheet.sections for row in section.rows]
    return {(row.gymnast.name, i): cell for row in rows for i, cell in enumerate(row.cells)}, sheet


def test_score_sheet_has_one_table_per_team_with_four_pair_columns(organizer, running_competition):
    response = organizer.get(reverse("competition:scores"))
    assert response.context["columns"] == 4
    assert [s.team.group for s in response.context["sheets"]] == [1, 2]  # ordered by group
    content = response.content.decode()
    # The filter offers apparatus pairs; "DG" marks the rotation, apart from the D score.
    assert "<label>Gerätepaar" in content and "DG 1–4: Durchgang" in content
    assert "Gerätepaar-Wertung" in content and "neutrale Abzüge" in content


def test_women_come_first_under_their_own_apparatus(organizer, running_competition):
    team = running_competition.teams.get(group=1)
    make_gymnast(team, Gender.MEN, name="Max")
    make_gymnast(team, Gender.WOMEN, name="Eva")
    response = organizer.get(reverse("competition:scores"))
    cells, sheet = _cells(response, team)
    women, men = sheet.sections
    assert women.label == "weiblich" and [row.gymnast.name for row in women.rows] == ["Eva"]
    assert men.label == "männlich" and [row.gymnast.name for row in men.rows] == ["Max"]
    assert [a for a, _, _ in women.headers] == [
        Apparatus.FLOOR_WOMEN, Apparatus.VAULT_WOMEN, Apparatus.UNEVEN_BARS, Apparatus.BALANCE_BEAM
    ]
    assert [a for a, _, _ in men.headers] == [
        Apparatus.FLOOR_MEN, Apparatus.VAULT_MEN, Apparatus.HORIZONTAL_BAR, Apparatus.PARALLEL_BARS
    ]
    # The rotation is the same for the whole team on a pair: in the header, not in every cell.
    assert [rotation for _, _, rotation in men.headers] == [1, 2, 3, 4]  # group 1 starts on pair 1
    assert '<abbr title="Durchgang 4">DG 4</abbr>' in response.content.decode()
    assert cells[("Max", 3)].apparatus == Apparatus.PARALLEL_BARS
    assert cells[("Max", 3)].rotation == 4  # group 1: pair 4 in rotation 4
    content = response.content.decode()
    assert "{#" not in content and "#}" not in content  # no template comment leaks into the page
    assert '<span class="fields"><label><span aria-hidden="true">D</span><input' in content.replace("\n", "").replace("  ", "")
    assert content.index("Stufenbarren") < content.index("Reck")


def test_cells_of_later_rotations_look_apart_and_inputs_name_gymnast_and_apparatus(organizer, running_competition):
    team = running_competition.teams.get(group=1)
    make_gymnast(team, Gender.WOMEN, name="Eva")
    response = organizer.get(reverse("competition:scores"))
    cells, _ = _cells(response, team)
    assert not cells[("Eva", 0)].future and cells[("Eva", 1)].future  # rotation 1 runs; vault comes in 2
    content = response.content.decode()
    assert 'aria-label="Eva, Boden (weiblich), D"' in content
    assert 'data-label="Eva am Boden (weiblich)"' in content
    assert "Änderungen an veröffentlichten Wertungen sind sofort öffentlich" in content
    assert 'hx-trigger="every 2s [window.scoreSheetIdle ? scoreSheetIdle() : true], refresh"' in content


def test_organizer_pages_say_when_they_were_updated_and_messages_can_be_closed(organizer, running_competition):
    content = organizer.get(reverse("competition:control")).content.decode()
    assert '<span class="fresh" data-fresh>Stand ' in content and "competition/live_status.js" in content
    assert 'data-rotation="1"' in content  # live_status.js removes messages when it changes
    assert '<span class="badge state-badge state-running">' in content  # the state next to the name
    response = post(organizer, "end_rotation", rotation=1)  # rejected: apparatus are still open
    assert messages_of(response)
    assert 'class="link close-message">Schließen</button>' in response.content.decode()


def test_a_team_with_only_men_has_no_women_section(organizer, running_competition):
    team = running_competition.teams.get(group=1)
    team.gymnasts.filter(gender=Gender.WOMEN).delete()
    make_gymnast(team, Gender.MEN, name="Max")
    _, sheet = _cells(organizer.get(reverse("competition:scores")), team)
    assert [section.label for section in sheet.sections] == ["männlich"]


def test_counting_scores_and_subtotals(organizer, running_competition):
    team = running_competition.teams.get(group=1)
    for execution in (8000, 9000, 7000):  # totals 11, 12, 10: the best two count
        _routine(team, Gender.WOMEN, Apparatus.FLOOR_WOMEN, execution)
    _routine(team, Gender.MEN, Apparatus.FLOOR_MEN, 8500)
    cells, sheet = _cells(organizer.get(reverse("competition:scores")), team)
    counting = sorted(c.total for c in cells.values() if c.routine and c.counting)
    assert counting == ["11.00", "11.50", "12.00"]
    # floor: women 23.00 + men 11.50; "–": the group's turn on the other pairs is still to come
    assert sheet.pair_totals == ["34.50", "–", "–", "–"]
    other = running_competition.teams.get(group=2)
    _, other_sheet = _cells(organizer.get(reverse("competition:scores")), other)
    assert other_sheet.pair_totals == ["–", "0.00", "–", "–"]  # on vault in rotation 1, nothing entered yet
    assert [count for _, count, _ in sheet.sections[0].headers] == ["3/3", "0/3", "0/3", "0/3"]
    assert [count for _, count, _ in sheet.sections[1].headers][0] == "1/3"
    assert sheet.total == "34.50"


def test_rotation_and_column_filters(organizer, running_competition):
    team = running_competition.teams.get(group=1)
    make_gymnast(team, Gender.WOMEN, name="Eva")
    url = reverse("competition:scores")
    cells, _ = _cells(organizer.get(url + "?rotation=2"), team)
    assert cells[("Eva", 1)].visible and cells[("Eva", 1)].editable  # vault: rotation 2 for group 1
    assert not cells[("Eva", 0)].visible and not cells[("Eva", 0)].editable
    response = organizer.get(url + "?column=3")
    assert response.context["columns"] == 1
    cells, _ = _cells(response, team)
    assert cells[("Eva", 0)].apparatus == Apparatus.UNEVEN_BARS
    assert organizer.get(url + "?column=9").context["columns"] == 4


def test_sheet_is_read_only_unless_running(organizer, ready_competition):
    make_gymnast(ready_competition.teams.first())
    content = organizer.get(reverse("competition:scores")).content.decode()
    assert "score-cell" not in content
    assert 'hx-trigger="every 2s' in content


def save(client, gymnast, apparatus, d="", e="", nd=""):
    return client.post(
        reverse("competition:save_cell"),
        {"gymnast": gymnast.pk, "apparatus": apparatus, "d": d, "e": e, "nd": nd},
    )


def test_saving_a_cell_creates_and_changes_a_routine(organizer, running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    response = save(organizer, gymnast, "FX_W", "3,4", "8.25", "0,1")
    assert response.status_code == 200
    routine = gymnast.routines.get()
    assert (routine.difficulty, routine.execution, routine.neutral) == (3400, 8250, 100)
    assert "11.55" in response.content.decode()
    save(organizer, gymnast, "FX_W", "3.4", "8.5", "")
    routine.refresh_from_db()
    assert (routine.execution, routine.neutral, routine.total) == (8500, 0, 11900)
    assert gymnast.routines.count() == 1


def test_emptying_a_cell_deletes_the_routine(organizer, running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    save(organizer, gymnast, "FX_W", "3", "8")
    save(organizer, gymnast, "FX_W")
    assert not gymnast.routines.exists()


@pytest.mark.parametrize(
    ("values", "message"),
    [
        (("3", "10.5", ""), "E muss zwischen 0 und 10"),
        (("3", "8.255", ""), "höchstens 2 Nachkommastellen"),
        (("abc", "8", ""), "keine Zahl"),
    ],
)
def test_invalid_input_is_shown_in_the_cell(organizer, running_competition, values, message):
    gymnast = make_gymnast(running_competition.teams.first())
    response = save(organizer, gymnast, "FX_W", *values)
    content = response.content.decode()
    assert message in content
    assert "has-error" in content
    assert f'value="{values[1]}"' in content  # the typed input is kept
    assert not gymnast.routines.exists()


def test_an_empty_field_in_the_sheet_counts_as_zero(organizer, running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    save(organizer, gymnast, "FX_W", "3", "", "")
    routine = gymnast.routines.get()
    assert (routine.difficulty, routine.execution, routine.neutral, routine.total) == (3000, 0, 0, 3000)


def test_routine_limit_applies_in_the_sheet(organizer, running_competition):
    team = running_competition.teams.first()
    for _ in range(3):
        _routine(team, Gender.WOMEN, Apparatus.FLOOR_WOMEN)
    fourth = make_gymnast(team)
    assert "bereits 3 Übungen" in save(organizer, fourth, "FX_W", "3", "8").content.decode()


def test_cells_cannot_be_saved_unless_running(organizer, ready_competition):
    gymnast = make_gymnast(ready_competition.teams.first())
    content = save(organizer, gymnast, "FX_W", "3", "8").content.decode()
    assert "während der Wettkampf läuft" in content
    assert not gymnast.routines.exists()


def test_unknown_cells_are_rejected(organizer, running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    assert save(organizer, gymnast, "XX", "3", "8").status_code == 400
    assert organizer.post(reverse("competition:save_cell"), {"gymnast": "999", "apparatus": "FX_W"}).status_code == 400


def test_judges_panels_cannot_save_cells(client, running_competition):
    gymnast = make_gymnast(running_competition.teams.first())
    client.force_login(running_competition.judges_panels.first().user)
    assert save(client, gymnast, "FX_W", "3", "8").status_code == 302
    assert not gymnast.routines.exists()


def test_admin_header_links_to_the_control(organizer):
    content = organizer.get(reverse("admin:index")).content.decode()
    assert reverse("competition:control") in content


# --- Team ranking (organizers) ---------------------------------------------------


def test_organizer_ranking_includes_the_active_rotation(organizer, running_competition):
    tv_a = running_competition.teams.get(name="TV A")
    tv_b = running_competition.teams.get(name="TV B")
    _routine(tv_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN, execution=8000)  # 11.00, rotation 1

    response = organizer.get(reverse("competition:ranking"))
    assert [(r.rank, r.team.name, r.total) for r in response.context["rows"]] == [(1, "TV A", "11.00"), (2, "TV B", "0.00")]
    content = response.content.decode()
    assert "noch nicht veröffentlicht" in content and "Das Publikum sieht noch keine Ergebnisse" in content
    assert "every 2s" in content

    competition = complete_all(running_competition)
    competition = services.end_rotation(competition)
    _routine(tv_b, Gender.MEN, Apparatus.HORIZONTAL_BAR, execution=9000)  # 12.00, rotation 2 (active)
    response = organizer.get(reverse("competition:ranking"))
    assert [r.team.name for r in response.context["rows"]] == ["TV B", "TV A"]
    assert "Stand nach Durchgang 1" in response.content.decode()

    # Up to rotation 1: only published scores, no notice
    response = organizer.get(reverse("competition:ranking") + "?durchgang=1")
    assert [r.total for r in response.context["rows"]] == ["11.00", "0.00"]
    assert "noch nicht veröffentlicht" not in response.content.decode()


def test_organizer_ranking_before_the_start(organizer, ready_competition):
    content = organizer.get(reverse("competition:ranking")).content.decode()
    assert "noch nicht begonnen" in content


def test_organizer_pages_use_the_public_names(organizer, running_competition):
    content = organizer.get(reverse("competition:control")).content.decode()
    assert ">Mannschaftswertung</a>" in content and ">Einzelergebnisse</a>" in content
    assert "Übungen" not in content


def test_read_only_cells_label_their_scores(organizer, running_competition):
    tv_a = running_competition.teams.get(name="TV A")
    _routine(tv_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN, execution=8000)
    services.close_competition(services.publish_final(_finish(running_competition)))
    content = organizer.get(reverse("competition:scores")).content.decode()
    assert "<i>D</i> 3.00" in content and "<i>E</i> 8.00" in content and "<i>ND</i> 0.00" in content


def _finish(competition):
    for _ in range(4):
        competition = services.end_rotation(complete_all(competition))
    return competition


def test_open_apparatus_show_their_tablet_status(organizer, running_competition):
    from datetime import timedelta

    from django.utils import timezone

    panels = {(p.pair_number, p.gender): p for p in running_competition.judges_panels.all()}
    now = timezone.now()
    panels[(1, "W")].__class__.objects.filter(pk=panels[(1, "W")].pk).update(tablet_seen=now)
    panels[(1, "M")].__class__.objects.filter(pk=panels[(1, "M")].pk).update(tablet_seen=now, tablet_unsent=2)
    panels[(2, "W")].__class__.objects.filter(pk=panels[(2, "W")].pk).update(tablet_seen=now - timedelta(minutes=5))
    content = organizer.get(reverse("competition:control")).content.decode()
    assert '<p class="tablet-status ok">Tablet verbunden</p>' in content
    assert "Tablet verbunden, 2 Wertungen noch nicht gesendet" in content
    assert "Tablet ohne Verbindung seit" in content
    # A tablet that has not logged in yet is a normal state before the panel starts: not red.
    assert '<p class="tablet-status idle">Tablet noch nicht angemeldet</p>' in content  # the men's vault panel
    # Completing in place of a panel whose tablet may still hold scores warns first; a tablet
    # that never logged in holds none.
    assert content.count("Achtung: Tablet") == 2


def test_the_control_page_does_not_repeat_the_navigation(organizer, running_competition):
    content = organizer.get(reverse("competition:control")).content.decode()
    assert content.count(f'href="{reverse("competition:ranking")}"') == 1  # only in the top bar


def test_the_start_checklist_links_to_the_fixes_and_adds_hints(organizer, db):
    competition = make_competition(num_groups=2)
    services.sync_judges_panels(competition)
    team = Team.objects.create(competition=competition, name="TV Leer", group=1)
    content = organizer.get(reverse("competition:control")).content.decode()
    change = reverse("admin:competition_competition_change", args=[competition.pk])
    assert f'href="{change}#judges_panels-group">' in content
    assert f'href="{reverse("admin:competition_team_change", args=[team.pk])}">TV Leer hat noch keine Turner/innen.</a>' in content
    assert "Die Zugangsdaten der Kampfgerichte sind noch nicht gedruckt." in content
    assert "<button type=\"button\" disabled>Wettkampf starten</button>" in content


def test_hints_do_not_block_the_start(organizer, ready_competition):
    content = organizer.get(reverse("competition:control")).content.decode()
    assert "Hinweise (verhindern den Start nicht)" in content  # TV A and TV B have no members yet
    assert f'action="{reverse("competition:start")}"' in content


# --- Best per apparatus (§9.5) ------------------------------------------------------


def test_best_per_apparatus_includes_unpublished_scores(organizer, running_competition):
    team = running_competition.teams.get(name="TV A")  # group 1: Floor in rotation 1
    gymnast = make_gymnast(team, Gender.WOMEN, "Anna")
    services.save_routine(routine_id=uuid.uuid4(), gymnast=gymnast, apparatus=Apparatus.FLOOR_WOMEN,
                          difficulty=3000, execution=8000, neutral=0)
    response = organizer.get(reverse("competition:best"))
    best = {item.apparatus: item.entries for item in response.context["best"]}
    assert [(e.place, e.routine.gymnast.name) for e in best[Apparatus.FLOOR_WOMEN]] == [(1, "Anna")]
    content = response.content.decode()
    assert "noch nicht veröffentlicht" in content
    assert "11.00" in content
    assert "<h2>Boden (weiblich)</h2>" in content  # one level below the page's h1
    assert reverse("competition:best") in organizer.get(reverse("competition:control")).content.decode()


def test_control_offers_the_theme_switch_and_the_tablet_follows_the_setting(client, organizer, running_competition):
    content = organizer.get(reverse("competition:control")).content.decode()
    assert "competition/theme.js" in content and 'class="theme-toggle"' in content
    client.force_login(running_competition.judges_panels.first().user)
    content = client.get(reverse("competition:tablet")).content.decode()
    assert "competition/theme.js" in content and "theme-toggle" not in content


def test_last_rotation_counts_as_unpublished_until_the_final_results(organizer, running_competition):
    team = running_competition.teams.get(group=1)  # on pair 4 in rotation 4
    competition = running_competition
    for _ in range(3):
        competition = services.end_rotation(complete_all(competition))
    _routine(team, Gender.WOMEN, Apparatus.BALANCE_BEAM)
    competition = services.end_rotation(complete_all(competition))
    response = organizer.get(reverse("competition:ranking"))
    assert response.context["rotation"] == 4 and response.context["includes_unpublished"]
    cells, _ = _cells(organizer.get(reverse("competition:scores")), team)
    beam = next(cell for cell in cells.values() if cell.routine)
    assert not beam.published and not beam.future  # performed, not public yet
    assert "Das Publikum sieht die Gerätebesten erst mit dem Endergebnis" in organizer.get(reverse("competition:best")).content.decode()
    services.publish_final(competition)
    assert not organizer.get(reverse("competition:ranking")).context["includes_unpublished"]
