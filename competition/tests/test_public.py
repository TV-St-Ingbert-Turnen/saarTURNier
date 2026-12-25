"""Public views: published results only, rotation and apparatus filters, progress, archive (§9)."""

from __future__ import annotations

import datetime
import uuid

import pytest
from django.urls import reverse

from competition import public_views, services
from competition.models import Competition
from competition.rules import Apparatus, CompetitionState, Gender
from competition.tests.conftest import make_competition, make_gymnast


def _routine(team, gender, apparatus, execution, gymnast=None, name=None):
    return services.save_routine(
        routine_id=uuid.uuid4(), gymnast=gymnast or make_gymnast(team, gender, name), apparatus=apparatus,
        difficulty=3000, execution=execution, neutral=0,
    )


def _end_rotation(competition: Competition) -> Competition:
    rotation = competition.status.active_rotation
    for apparatus in Apparatus:
        if competition.status.apparatus_state(rotation, apparatus) is not None:
            competition = services.complete_apparatus(competition, apparatus)
    return services.end_rotation(competition)


def _url(name, competition, **query):
    url = reverse(f"competition:{name}", args=[competition.pk])
    return url + ("?" + "&".join(f"{k}={v}" for k, v in query.items()) if query else "")


@pytest.fixture
def teams(running_competition):
    """TV A is in group 1 (Floor in rotation 1), TV B in group 2 (Vault in rotation 1)."""
    return running_competition.teams.get(name="TV A"), running_competition.teams.get(name="TV B")


def test_start_page_without_competition(client, db):
    assert "noch keinen Wettkampf" in client.get(reverse("competition:public_index")).content.decode()


def test_start_page_opens_the_current_competition(client, running_competition):
    response = client.get(reverse("competition:public_index"))
    assert response.url == _url("public_ranking", running_competition)


def test_competition_selector_opens_the_same_page_of_another_competition(client, running_competition):
    url = reverse("competition:public_index") + f"?wettkampf={running_competition.pk}&ansicht=einzel"
    assert client.get(url).url == _url("public_individual", running_competition)
    assert client.get(reverse("competition:public_index") + "?wettkampf=999").status_code == 404


def test_nothing_is_published_before_the_first_rotation_ends(client, running_competition, teams):
    _routine(teams[0], Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000)  # 11.00, not published yet
    for name in ("public_ranking", "public_individual"):
        content = client.get(_url(name, running_competition)).content.decode()
        assert "noch keine Ergebnisse veröffentlicht" in content
        assert _url("public_progress", running_competition) in content
        assert "11.00" not in content


def test_ranking_counts_the_best_two_per_apparatus(client, running_competition, teams):
    tv_a, tv_b = teams
    for execution in (8000, 7000, 6000):  # 11.00, 10.00, 9.00: the best two count
        _routine(tv_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN, execution)
    _routine(tv_b, Gender.MEN, Apparatus.VAULT_MEN, 9500)  # 12.50
    competition = _end_rotation(running_competition)
    _routine(tv_b, Gender.MEN, Apparatus.FLOOR_MEN, 9000)  # rotation 2, not published

    rows = client.get(_url("public_ranking", competition)).context["rows"]
    assert [(r.rank, r.team.name, r.total) for r in rows] == [(1, "TV A", "21.00"), (2, "TV B", "12.50")]
    # "–": the team's turn on that pair comes in a later rotation
    assert rows[0].pair_totals == ["21.00", "–", "–", "–"]
    assert rows[1].pair_totals == ["–", "12.50", "–", "–"]
    assert rows[0].pairs[:2] == [("Boden", "21.00"), ("Sprung", "–")]
    assert 'class="pair-line"><span><span>Boden</span> <span class="value">21.00</span></span>' in client.get(_url("public_ranking", competition)).content.decode()


def test_a_pair_performed_without_counting_scores_shows_zero(client, running_competition, teams):
    _routine(teams[1], Gender.MEN, Apparatus.VAULT_MEN, 9500)
    competition = _end_rotation(running_competition)  # TV A was on floor without routines
    rows = client.get(_url("public_ranking", competition)).context["rows"]
    assert {row.team.name: row.pair_totals[0] for row in rows} == {"TV A": "0.00", "TV B": "–"}


def test_equal_points_share_a_rank(client, running_competition, teams):
    _routine(teams[0], Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000)
    _routine(teams[1], Gender.WOMEN, Apparatus.VAULT_WOMEN, 8000)
    competition = _end_rotation(running_competition)
    rows = client.get(_url("public_ranking", competition)).context["rows"]
    assert [row.rank for row in rows] == [1, 1]


def test_individual_results_mark_counting_and_current_routines(client, running_competition, teams):
    tv_a, tv_b = teams
    for execution, name in ((8000, "Anna"), (7000, "Berta"), (6000, "Clara")):
        _routine(tv_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN, execution, name=name)
    _routine(tv_b, Gender.MEN, Apparatus.VAULT_MEN, 9500, name="Dirk")
    competition = _end_rotation(running_competition)

    response = client.get(_url("public_individual", competition))
    results = response.context["teams"]
    assert [r.team.name for r in results] == ["TV A", "TV B"]  # by rank
    floor = {row.gymnast.name: row.cells[0] for row in results[0].sections[0].rows}
    assert {name: cell.counting for name, cell in floor.items()} == {"Anna": True, "Berta": True, "Clara": False}
    assert (floor["Anna"].d, floor["Anna"].e, floor["Anna"].nd, floor["Anna"].total) == ("3.00", "8.00", "0.00", "11.00")
    assert results[0].column_totals == [(1, "21.00"), (2, "–"), (3, "–"), (4, "–")]
    content = response.content.decode()
    assert "Gerätepaar\n" in content and "Gerätepaar-Wertung" in content and "neutrale Abzüge" in content
    content = response.content.decode()
    assert 'class="cell readonly pc p1 counting"' in content
    # Counting scores are also named for screen readers, not only shown in bold
    assert content.count('<span class="visually-hidden"> (in der Wertung)</span>') == 3  # Anna, Berta, Dirk
    # Phones show one pair at a time; these classes let them hide rows without a routine on it
    assert '<tr class="gymnast has-p1">' in content
    assert '<p class="pending p2">Sprung: noch nicht geturnt (Durchgang 2)' in content
    # ... and point to the pairs the team has results on, as links to their tabs
    assert results[0].done_pairs == [(1, "Boden")]
    assert 'class="link pair-link"' in content and 'data-pair="1">Boden</button>' in content
    assert 'aria-pressed="false"' in content  # public.js marks the chosen tab
    assert '<nav class="pair-tabs"' in content
    assert 'class="cell readonly pc p1"' in content
    assert "<i>D</i> 3.00" in content and "<i>E</i> 8.00" in content and "<i>ND</i> 0.00" in content


def test_columns_are_apparatus_pairs_with_women_first(client, running_competition, teams):
    tv_a = teams[0]
    _routine(tv_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000, name="Anna")
    make_gymnast(tv_a, Gender.MEN, "Bernd")
    competition = _end_rotation(running_competition)

    response = client.get(_url("public_individual", competition))
    women, men = response.context["teams"][0].sections
    assert (women.label, [row.gymnast.name for row in women.rows]) == ("weiblich", ["Anna"])
    assert (men.label, [row.gymnast.name for row in men.rows]) == ("männlich", ["Bernd"])
    assert women.apparatus == [Apparatus.FLOOR_WOMEN, Apparatus.VAULT_WOMEN, Apparatus.UNEVEN_BARS, Apparatus.BALANCE_BEAM]
    assert men.apparatus == [Apparatus.FLOOR_MEN, Apparatus.VAULT_MEN, Apparatus.HORIZONTAL_BAR, Apparatus.PARALLEL_BARS]
    table = response.content.decode().split('<table class="sheet all-pairs todo-p2 todo-p3 todo-p4">')[1]
    assert table.index("weiblich") < table.index("Schwebebalken") < table.index("männlich") < table.index("Barren</th>")


def test_apparatus_filter_shows_one_pair_column(client, running_competition, teams):
    tv_a = teams[0]
    _routine(tv_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000, name="Anna")
    make_gymnast(tv_a, Gender.MEN, "Bernd")
    competition = _end_rotation(running_competition)

    response = client.get(_url("public_individual", competition, geraet="boden"))
    assert response.context["columns"] == 1
    (women,) = response.context["teams"][0].sections  # Bernd has no floor routine: not listed
    assert women.apparatus == [Apparatus.FLOOR_WOMEN] and [row.gymnast.name for row in women.rows] == ["Anna"]
    assert len(women.rows[0].cells) == 1
    assert response.context["teams"][0].column_totals == [(1, "11.00")]
    assert '<nav class="pair-tabs"' not in response.content.decode()

    # A pair the team has not reached yet: one line instead of the table
    response = client.get(_url("public_individual", competition, geraet="schwebebalken-barren"))
    result = response.context["teams"][0]
    assert [(item.label, item.rotation) for item in result.pending] == [("Schwebebalken / Barren", 4)]
    content = response.content.decode()
    assert '<p class="pending p4 shown">Schwebebalken / Barren: noch nicht geturnt (Durchgang 4)</p>' in content
    assert "Anna" not in content

    response = client.get(_url("public_individual", competition, geraet="unbekannt"))
    assert response.context["columns"] == 4
    assert response.context["column_value"] == ""


def test_rotation_selector_shows_results_up_to_the_selected_rotation(client, running_competition, teams):
    tv_a = teams[0]
    anna = _routine(tv_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000).gymnast  # rotation 1
    competition = _end_rotation(running_competition)
    _routine(tv_a, Gender.WOMEN, Apparatus.VAULT_WOMEN, 9000, gymnast=anna)  # rotation 2
    competition = _end_rotation(competition)

    response = client.get(_url("public_ranking", competition))
    assert response.context["rotation"] == 2
    assert response.context["rows"][0].total == "23.00"
    assert list(response.context["rotation_choices"]) == [1]  # plus "bis 2 (aktuell)"
    assert "bis 3" not in response.content.decode()

    response = client.get(_url("public_ranking", competition, durchgang=1))
    assert response.context["rows"][0].total == "11.00"
    cells = client.get(_url("public_individual", competition, durchgang=1)).context["teams"][0].sections[0].rows[0].cells
    assert [cell.total for cell in cells[:2]] == ["11.00", ""]  # rotation 2 not shown yet

    # Nothing beyond the latest published rotation
    assert client.get(_url("public_ranking", competition, durchgang=3)).context["rotation"] == 2


def test_organizer_corrections_to_earlier_rotations_show_up(client, running_competition, teams):
    routine = _routine(teams[0], Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000)
    competition = _end_rotation(running_competition)
    services.save_routine(
        routine_id=routine.pk, gymnast=routine.gymnast, apparatus=Apparatus.FLOOR_WOMEN,
        difficulty=3500, execution=8000, neutral=0,
    )
    assert client.get(_url("public_ranking", competition)).context["rows"][0].total == "11.50"


def test_polling_gets_not_modified_until_something_is_published(client, running_competition, teams):
    anna = _routine(teams[0], Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000).gymnast
    competition = _end_rotation(running_competition)
    url = _url("public_individual", competition)
    response = client.get(url)
    etag = response["ETag"]
    assert "no-cache" in response["Cache-Control"]
    assert 'every 10s' in response.content.decode()

    # A score in the running rotation is not public: still not modified
    _routine(teams[0], Gender.WOMEN, Apparatus.VAULT_WOMEN, 9000, gymnast=anna)
    assert client.get(url, HTTP_IF_NONE_MATCH=etag).status_code == 304

    _end_rotation(competition)
    assert client.get(url, HTTP_IF_NONE_MATCH=etag).status_code == 200


def test_a_server_restart_invalidates_cached_pages(client, running_competition, teams, monkeypatch):
    _routine(teams[0], Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000)
    competition = _end_rotation(running_competition)
    url = _url("public_individual", competition)
    etag = client.get(url)["ETag"]
    assert client.get(url, HTTP_IF_NONE_MATCH=etag).status_code == 304
    # A new process (e.g. after an update that changed the page) must not confirm the old copy.
    monkeypatch.setattr(public_views, "SERVER_INSTANCE", "restarted")
    assert client.get(url, HTTP_IF_NONE_MATCH=etag).status_code == 200


def test_progress_shows_the_schedule_and_completed_pairs_without_scores(client, running_competition, teams):
    _routine(teams[0], Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000)
    competition = services.complete_apparatus(running_competition, Apparatus.FLOOR_WOMEN)
    competition = services.complete_apparatus(competition, Apparatus.FLOOR_MEN)

    response = client.get(_url("public_progress", competition))
    rotations = response.context["rotations"]
    first = rotations[0].pairs
    assert [(p.label, p.group, p.teams, p.completed) for p in first] == [
        ("Boden", "Riege 1", ["TV A"], True), ("Sprung", "Riege 2", ["TV B"], False),
        ("Stufenbarren / Reck", "frei", [], False), ("Schwebebalken / Barren", "frei", [], False),
    ]
    assert [(p.group, p.completed) for p in rotations[1].pairs[1:3]] == [("Riege 1", False), ("Riege 2", False)]
    assert [r.state_label for r in rotations] == ["aktiv", "ausstehend", "ausstehend", "ausstehend"]
    content = response.content.decode()
    assert '<small class="teams"><span class="team">TV A</span></small>' in content  # names do not break
    assert "11.00" not in content


def test_the_competition_selector_appears_only_with_several_competitions(client, running_competition):
    assert 'id="competition-select"' not in client.get(_url("public_progress", running_competition)).content.decode()
    make_competition(name="Vorjahr", date=datetime.date(2020, 3, 14), state=CompetitionState.ARCHIVED)
    content = client.get(_url("public_progress", running_competition)).content.decode()
    assert 'id="competition-select"' in content and "<label>Wettkampf" in content
    assert 'href="#competition-select">Andere Wettkämpfe</a>' in content  # near the title


def test_archived_competitions_stay_viewable(client, running_competition, teams):
    _routine(teams[0], Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000)
    competition = running_competition
    for _ in range(4):
        competition = _end_rotation(competition)
    old = services.close_competition(services.publish_final(competition))

    # With only archived competitions, the start page opens the most recent one
    assert client.get(reverse("competition:public_index")).url == _url("public_ranking", old)

    # A new competition in setup does not replace the last results on the start page ...
    new = make_competition(name="saarTURNier 2028", date=datetime.date(2028, 3, 12))
    assert client.get(reverse("competition:public_index")).url == _url("public_ranking", old)
    # ... but its own address works, and it is in the competition selector
    assert client.get(_url("public_ranking", new)).status_code == 200

    response = client.get(_url("public_ranking", old))
    assert response.context["rows"][0].total == "11.00"
    assert response.context["rotation"] == 4
    content = response.content.decode()
    assert "Archiv" in content
    assert 'class="live-status"' not in content  # nothing runs any more
    assert 'hx-trigger' not in content  # and nothing changes: no refresh
    assert "saarTURNier 2028 (12.03.2028)" in content  # in the competition selector

    # The new competition has nothing published yet
    assert "noch keine Ergebnisse" in client.get(_url("public_ranking", new)).content.decode()


def test_pages_show_the_logo(client, running_competition):
    for url in (_url("public_ranking", running_competition), reverse("competition:judge_login")):
        assert "competition/logo.svg" in client.get(url).content.decode()


# --- Best per apparatus (§9.5) ------------------------------------------------------


def test_best_per_apparatus_is_public_only_with_the_final_results(client, running_competition, teams):
    tv_a, tv_b = teams
    _routine(tv_a, Gender.WOMEN, Apparatus.FLOOR_WOMEN, 8000, name="Anna")  # 11.00
    competition = _end_rotation(running_competition)

    response = client.get(_url("public_best", competition))
    content = response.content.decode()
    assert "erscheinen mit dem Endergebnis" in content
    assert "Anna" not in content and "best" not in response.context
    # No link to it while the competition runs
    assert _url("public_best", competition) not in client.get(_url("public_ranking", competition)).content.decode()

    for _ in range(3):
        competition = _end_rotation(competition)
    # Rotation 4 has ended, but the final results are not published: still hidden
    assert "best" not in client.get(_url("public_best", competition)).context
    competition = services.publish_final(competition)  # e.g. at the award ceremony, before closing
    response = client.get(_url("public_best", competition))
    best = {item.apparatus: item.entries for item in response.context["best"]}
    assert [(e.place, e.routine.gymnast.name, e.team.name) for e in best[Apparatus.FLOOR_WOMEN]] == [(1, "Anna", "TV A")]
    assert best[Apparatus.FLOOR_MEN] == []
    content = response.content.decode()
    assert "11.00" in content
    assert _url("public_best", competition) in client.get(_url("public_ranking", competition)).content.decode()


def test_best_per_apparatus_ties_break_by_e_then_d(client, running_competition, teams):
    tv_a, tv_b = teams
    # 12.00 each: E 8.50 beats E 8.00; then 11.00 vs. 11.00 with equal E and D share 3rd place
    services.save_routine(routine_id=uuid.uuid4(), gymnast=make_gymnast(tv_a, Gender.WOMEN, "Low E"),
                          apparatus=Apparatus.FLOOR_WOMEN, difficulty=4000, execution=8000, neutral=0)
    services.save_routine(routine_id=uuid.uuid4(), gymnast=make_gymnast(tv_a, Gender.WOMEN, "High E"),
                          apparatus=Apparatus.FLOOR_WOMEN, difficulty=3500, execution=8500, neutral=0)
    for team, name in ((tv_a, "Tie 1"), (tv_b, "Tie 2")):  # at most 3 routines per team and apparatus
        services.save_routine(routine_id=uuid.uuid4(), gymnast=make_gymnast(team, Gender.WOMEN, name),
                              apparatus=Apparatus.FLOOR_WOMEN, difficulty=3000, execution=8000, neutral=0)
    competition = running_competition
    for _ in range(4):
        competition = _end_rotation(competition)
    competition = services.close_competition(services.publish_final(competition))
    best = {item.apparatus: item.entries for item in client.get(_url("public_best", competition)).context["best"]}
    assert [(e.place, e.routine.gymnast.name) for e in best[Apparatus.FLOOR_WOMEN]] == [
        (1, "High E"), (2, "Low E"), (3, "Tie 1"), (3, "Tie 2"),
    ]


def test_start_page_switches_to_the_new_competition_when_it_starts(client, ready_competition):
    old = make_competition(name="Vorjahr", date=datetime.date(2020, 3, 14), state=CompetitionState.ARCHIVED)
    start_page = reverse("competition:public_index")
    assert client.get(start_page).url == _url("public_ranking", old)  # new one still in setup
    services.start_competition(ready_competition)
    assert client.get(start_page).url == _url("public_ranking", ready_competition)


def test_start_page_opens_a_first_competition_in_setup(client, ready_competition):
    assert client.get(reverse("competition:public_index")).url == _url("public_ranking", ready_competition)


def test_pages_offer_the_theme_switch(client, running_competition):
    content = client.get(_url("public_progress", running_competition)).content.decode()
    assert "competition/theme.js" in content and 'class="theme-toggle"' in content


def test_pages_say_which_rotation_is_running_and_when_they_were_updated(client, running_competition, teams):
    for name in ("public_ranking", "public_individual", "public_progress"):
        content = client.get(_url(name, running_competition)).content.decode()
        assert "<strong>Durchgang 1 läuft</strong> · Ergebnisse erscheinen, sobald er beendet ist" in content
        assert '<span class="fresh" data-fresh>Stand ' in content  # live_status.js keeps the time current
        assert 'rel="icon" href="/static/competition/favicon.svg"' in content
    competition = _end_rotation(running_competition)
    content = client.get(_url("public_ranking", competition)).content.decode()
    assert "Durchgang 2 läuft" in content


def test_last_rotation_is_published_only_with_the_final_results(client, running_competition, teams):
    tv_a, tv_b = teams
    competition = running_competition
    for _ in range(3):
        competition = _end_rotation(competition)
    # TV A (group 1) is on pair 4 in rotation 4
    _routine(tv_a, Gender.WOMEN, Apparatus.BALANCE_BEAM, 8000, name="Beam")
    competition = _end_rotation(competition)
    url = _url("public_ranking", competition)
    response = client.get(url)
    assert response.context["rotation"] == 3
    assert "Alle Durchgänge sind beendet" in response.content.decode()
    assert "11.00" not in client.get(_url("public_individual", competition)).content.decode()
    etag = response["ETag"]
    assert client.get(url, HTTP_IF_NONE_MATCH=etag).status_code == 304
    # Publishing changes what the public sees, so the next poll gets the new page
    services.publish_final(competition)
    response = client.get(url, HTTP_IF_NONE_MATCH=etag)
    assert response.status_code == 200 and response.context["rotation"] == 4
    assert "11.00" in client.get(_url("public_individual", competition)).content.decode()
