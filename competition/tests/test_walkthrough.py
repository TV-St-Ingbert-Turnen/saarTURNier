"""The test competition walkthrough of spec §12: the end-to-end acceptance test.

One competition with 2 rotation groups runs from setup to the archive through the real
pages, each role with its own browser session: the organizer uses the admin and the
control pages, each judges panel logs in with its printed credentials and uses the
tablet's endpoints, and a visitor watches the public views. The step numbers in the
comments are those of §12.
"""

from __future__ import annotations

import json
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from competition.models import Competition, Gymnast, JudgesPanel, Routine, Team
from competition.rules import Apparatus, CompetitionState, Gender, RotationState

pytestmark = pytest.mark.django_db

MEMBERS = [("Anna", Gender.WOMEN), ("Berta", Gender.WOMEN), ("Clara", Gender.WOMEN), ("Dora", Gender.WOMEN),
           ("Emil", Gender.MEN), ("Fritz", Gender.MEN), ("Gustav", Gender.MEN)]


# --- Helpers ---------------------------------------------------------------------------


def form_data(client: Client, url: str) -> dict:
    """The POST data of an admin change form as rendered, including all inlines."""
    response = client.get(url)
    assert response.status_code == 200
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


def add_rows(data: dict, prefix: str, rows: list[dict]) -> dict:
    """Fill new rows into an inline formset of form_data()."""
    total = int(data[f"{prefix}-TOTAL_FORMS"])
    for index, row in enumerate(rows, start=total):
        data.update({f"{prefix}-{index}-{name}": value for name, value in row.items()})
    data[f"{prefix}-TOTAL_FORMS"] = total + len(rows)
    return data


def row_index(data: dict, prefix: str, field: str, value) -> int:
    return next(
        i for i in range(int(data[f"{prefix}-TOTAL_FORMS"])) if data.get(f"{prefix}-{i}-{field}") == value
    )


def messages_of(response) -> list[str]:
    return [str(message) for message in response.context["messages"]]


def gymnast(name: str) -> Gymnast:
    return Gymnast.objects.get(name=name)


class Judge:
    """A judges panel's tablet: logged in with the printed credentials (§2.2)."""

    def __init__(self, panel: JudgesPanel, password: str):
        self.panel = panel
        self.client = Client()
        response = self.client.post(
            reverse("competition:judge_login"), {"username": panel.user.username, "password": password}
        )
        assert response.status_code == 302, response.content.decode()

    def view(self):
        return self.client.get(reverse("competition:tablet")).context["view"]

    def submit(self, name: str, d: str = "3", e: str = "8", nd: str = "", op: str = "save", **extra):
        view = self.view()
        data = {"op": op, "id": str(uuid.uuid4()), "gymnast": gymnast(name).pk,
                "apparatus": view.apparatus.value, "rotation": view.rotation, "d": d, "e": e, "nd": nd} | extra
        response = self.client.post(
            reverse("competition:judge_submit"), json.dumps(data), content_type="application/json"
        )
        return response.status_code, response.json()

    def complete(self) -> list[str]:
        view = self.view()
        response = self.client.post(
            reverse("competition:judge_complete"),
            {"apparatus": view.apparatus.value, "rotation": view.rotation},
            follow=True,
        )
        return messages_of(response)


class Organizer:
    def __init__(self):
        self.client = Client()
        self.client.force_login(get_user_model().objects.create_superuser("orga", password="geheim-123"))

    def control(self, name: str, *args, **data) -> str:
        """POST an action of the control page; returns its messages (and any left from the admin)."""
        response = self.client.post(reverse(f"competition:{name}", args=args), data, follow=True)
        return " ".join(messages_of(response))

    def save_cell(self, name: str, apparatus: Apparatus, d: str, e: str, nd: str = "0"):
        response = self.client.post(
            reverse("competition:save_cell"),
            {"gymnast": gymnast(name).pk, "apparatus": apparatus.value, "d": d, "e": e, "nd": nd},
        )
        assert response.status_code == 200
        return response.context["cell"]


class Visitor:
    def __init__(self):
        self.client = Client()

    def get(self, name: str, competition: Competition, **query):
        response = self.client.get(reverse(f"competition:{name}", args=[competition.pk]), query)
        assert response.status_code == 200
        return response

    def ranking(self, competition: Competition, **query) -> dict[str, str]:
        rows = self.get("public_ranking", competition, **query).context["rows"]
        return {row.team.name: row.total for row in rows}


def play_rotation(judges: list[Judge]) -> None:
    """Every panel scores the first two gymnasts of each team at its apparatus, then completes it."""
    for judge in judges:
        view = judge.view()
        assert view.apparatus is not None and view.state.name == "OPEN"
        for team in view.teams:
            for entry in team.gymnasts[:2]:
                status, data = judge.submit(entry.name)
                assert status == 200, data
        assert "ist abgeschlossen" in judge.complete()[0]


# --- The walkthrough ---------------------------------------------------------------------


def test_competition_walkthrough():
    organizer, visitor = Organizer(), Visitor()
    admin = organizer.client

    # 1. Create a competition with 2 groups and several teams; they are distributed automatically,
    #    and the organizer moves one team.
    url = reverse("admin:competition_competition_add")
    data = form_data(admin, url) | {"name": "saarTURNier 2027", "date": "2027-03-14", "num_groups": 2}
    add_rows(data, "teams", [{"name": "TV A"}, {"name": "TV B"}, {"name": "TV C"}])
    response = admin.post(url, data)
    assert response.status_code == 302, response.content.decode()
    competition = Competition.objects.get()
    groups = dict(competition.teams.values_list("name", "group"))
    assert groups == {"TV A": 1, "TV B": 2, "TV C": 1}  # sizes differ by at most one

    change_url = reverse("admin:competition_competition_change", args=[competition.pk])
    data = form_data(admin, change_url)
    data[f"teams-{row_index(data, 'teams', 'name', 'TV C')}-group"] = 2
    assert admin.post(change_url, data).status_code == 302
    assert dict(competition.teams.values_list("name", "group")) == {"TV A": 1, "TV B": 2, "TV C": 2}

    # 2. Enter the team members by hand.
    for team in Team.objects.all():
        team_url = reverse("admin:competition_team_change", args=[team.pk])
        suffix = team.name[-1]
        rows = [{"name": f"{name} {suffix}", "gender": gender.value} for name, gender in MEMBERS]
        response = admin.post(team_url, add_rows(form_data(admin, team_url), "gymnasts", rows))
        assert response.status_code == 302, response.content.decode()
    assert Gymnast.objects.count() == 3 * len(MEMBERS)

    # 3. 2 judges panel pairs with 4 logins: one covers Floor and Bars, the other Vault and
    #    Beam / Parallel Bars; their routes are shown. Starting is rejected without judges.
    panels = {(p.pair_number, p.gender): p for p in competition.judges_panels.select_related("user")}
    assert len(panels) == 4
    content = admin.get(change_url).content.decode()
    route = '<span class="route-step"><b>{}</b> {}</span>'
    steps = ["Boden (w)", "Stufenbarren", "Stufenbarren", "Boden (w)"]
    assert "".join(route.format(n, a) for n, a in enumerate(steps, 1)) in content
    steps = ["Sprung (m)", "Sprung (m)", "Barren", "Barren"]
    assert "".join(route.format(n, a) for n, a in enumerate(steps, 1)) in content
    assert "noch keine Kampfrichter/innen eingetragen" in organizer.control("start")
    assert Competition.objects.get().state == CompetitionState.SETUP

    for number, panel in enumerate(panels.values(), start=1):
        panel_url = reverse("admin:competition_judgespanel_change", args=[panel.pk])
        data = {"judges-TOTAL_FORMS": 1, "judges-INITIAL_FORMS": 0, "judges-MIN_NUM_FORMS": 1,
                "judges-MAX_NUM_FORMS": 1000, "judges-0-name": f"Kampfrichterin {number}"}
        assert admin.post(panel_url, data).status_code == 302
    response = admin.post(
        reverse("admin:competition_competition_credentials", args=[competition.pk]), {"confirm": "yes"}
    )
    credentials = {(panel.pair_number, panel.gender): password for panel, password in response.context["credentials"]}
    content = response.content.decode()
    assert all(password in content for password in credentials.values())
    judges = {key: Judge(panel, credentials[key]) for key, panel in panels.items()}
    floor_w, floor_m = judges[(1, Gender.WOMEN)], judges[(1, Gender.MEN)]
    vault_w, vault_m = judges[(2, Gender.WOMEN)], judges[(2, Gender.MEN)]

    # 4. Start: rotation 1 becomes ACTIVE, and adding a team is rejected.
    assert "Durchgang 1 läuft" in organizer.control("start")
    competition = Competition.objects.get()
    assert competition.status.rotation_state(1) == RotationState.ACTIVE
    team_add = reverse("admin:competition_team_add")
    assert admin.get(team_add).status_code == 403  # not offered after the start
    response = admin.post(team_add, {"competition": competition.pk, "name": "TV Spät", "group": 1})
    assert response.status_code == 403
    assert Team.objects.count() == 3

    # 5. Judges see the teams and gymnasts of their group at their panel pair's apparatus.
    view = floor_w.view()
    assert (view.rotation, view.apparatus) == (1, Apparatus.FLOOR_WOMEN)
    assert [team.name for team in view.teams] == ["TV A"]
    assert [g.name for g in view.teams[0].gymnasts] == ["Anna A", "Berta A", "Clara A", "Dora A"]
    view = vault_m.view()
    assert view.apparatus == Apparatus.VAULT_MEN
    assert [team.name for team in view.teams] == ["TV B", "TV C"]
    assert [g.name for g in view.teams[0].gymnasts] == ["Emil B", "Fritz B", "Gustav B"]

    # 6. 3 routines for one team on one apparatus; a 4th, a second one for the same gymnast
    #    and an invalid value are rejected.
    for name, e in (("Anna A", "8"), ("Berta A", "7"), ("Clara A", "6")):
        assert floor_w.submit(name, e=e)[0] == 200
    status, data = floor_w.submit("Dora A")
    assert status == 422 and "bereits 3 Übungen" in data["error"]
    floor_w.submit("Anna A", e="8")  # entered again with a new id (e.g. after a reload)
    assert Routine.objects.filter(gymnast=gymnast("Anna A")).count() == 1
    response = admin.post(
        reverse("admin:competition_routine_add"),
        {"gymnast": gymnast("Anna A").pk, "apparatus": "FX_W", "difficulty": "3", "execution": "5", "neutral": "0"},
    )
    assert response.status_code == 200 and "bereits eine Übung" in response.content.decode()
    status, data = floor_w.submit("Dora A", e="10.5")
    assert status == 422 and "zwischen 0 und 10" in data["error"]
    assert Routine.objects.count() == 3

    # 7. A judge deletes a wrong routine and enters it again for the right gymnast.
    assert floor_w.submit("Clara A", op="delete")[1] == {"ok": True}
    assert floor_w.submit("Dora A", e="6")[0] == 200
    assert sorted(Routine.objects.values_list("gymnast__name", flat=True)) == ["Anna A", "Berta A", "Dora A"]

    # 8. Judges complete their apparatus, one with 0 routines; the organizer reopens one,
    #    and it is completed again.
    assert "Boden (weiblich) ist abgeschlossen." in floor_w.complete()[0]
    for name, d, e in (("Emil A", "4", "8"), ("Fritz A", "4", "7")):
        assert floor_m.submit(name, d=d, e=e)[0] == 200
    floor_m.complete()
    for name, e in (("Anna B", "8"), ("Anna C", "9")):
        assert vault_w.submit(name, e=e)[0] == 200
    vault_w.complete()
    assert "Sprung (männlich) ist abgeschlossen." in vault_m.complete()[0]  # 0 routines
    assert "wieder geöffnet" in organizer.control("reopen_apparatus", "VT_W", rotation=1)
    progress = visitor.get("public_progress", competition).context["rotations"][0]
    assert [(p.group, p.completed) for p in progress.pairs] == [("Riege 1", True), ("Riege 2", False), ("frei", False), ("frei", False)]
    assert vault_w.submit("Berta B", e="7")[0] == 200
    vault_w.complete()
    assert Competition.objects.get().status.ready_to_end

    # 9. The organizer edits a score.
    cell = organizer.save_cell("Anna A", Apparatus.FLOOR_WOMEN, "3", "8.5")
    assert (cell.error, cell.total) == ("", "11.50")

    # 10. Before the rotation ends, the public views show none of its scores; the progress
    #     view shows which apparatus pairs are completed.
    for page in ("public_ranking", "public_individual"):
        response = visitor.get(page, competition)
        assert response.context["latest_rotation"] == 0
        assert "noch keine Ergebnisse veröffentlicht" in response.content.decode()
        assert "11.50" not in response.content.decode()
    progress = visitor.get("public_progress", competition).context["rotations"][0]
    assert [(p.group, p.completed) for p in progress.pairs] == [("Riege 1", True), ("Riege 2", True), ("frei", False), ("frei", False)]

    # 11. Ending rotation 1 publishes it: shown by default, counting scores marked, the best 2
    #     per apparatus count; rotation 2 starts, and the panels follow their routes.
    assert "Durchgang 2 läuft" in organizer.control("end_rotation", rotation=1)
    response = visitor.get("public_ranking", competition)
    assert response.context["rotation"] == 1
    # TV A: floor women 11.50 + 10.00 (Dora's 9.00 does not count) + men 12.00 + 11.00
    assert visitor.ranking(competition) == {"TV A": "44.50", "TV B": "21.00", "TV C": "12.00"}
    team_a = visitor.get("public_individual", competition).context["teams"][0]
    women = {row.gymnast.name: row.cells[0] for row in team_a.sections[0].rows}
    assert {name: cell.counting for name, cell in women.items() if cell.routine} == {
        "Anna A": True, "Berta A": True, "Dora A": False
    }
    competition = Competition.objects.get()
    assert competition.status.active_rotation == 2
    # Panel pair 1 moves from Floor to Bars; panel pair 2 stays on Vault, where group 1 arrives.
    assert (floor_w.view().apparatus, floor_m.view().apparatus) == (Apparatus.UNEVEN_BARS, Apparatus.HORIZONTAL_BAR)
    assert [t.name for t in floor_w.view().teams] == ["TV B", "TV C"]
    assert (vault_w.view().apparatus, vault_m.view().apparatus) == (Apparatus.VAULT_WOMEN, Apparatus.VAULT_MEN)
    assert [t.name for t in vault_w.view().teams] == ["TV A"]

    # 12. A judge's score for rotation 1 is now rejected.
    status, data = floor_w.submit("Clara A", apparatus="FX_W", rotation=1)
    assert status == 422 and "nicht mehr aktiv" in data["error"]
    status, data = floor_w.submit("Anna A", apparatus="FX_W", rotation=1, e="9")
    assert status == 422
    assert Routine.objects.get(gymnast__name="Anna A", apparatus="FX_W").execution == 8500

    # 13. The organizer adds a routine to rotation 1 after it has ended; the public views
    #     show the correction with the next refresh.
    etag = visitor.get("public_ranking", competition)["ETag"]
    cell = organizer.save_cell("Gustav A", Apparatus.FLOOR_MEN, "4", "9")
    assert cell.error == "" and cell.rotation == 1
    response = visitor.client.get(
        reverse("competition:public_ranking", args=[competition.pk]), HTTP_IF_NONE_MATCH=etag
    )
    assert response.status_code == 200  # changed, not "304 Not Modified"
    assert visitor.ranking(competition)["TV A"] == "46.50"  # men's floor: 13.00 + 12.00

    # 14. A late substitute joins a team; deleting a gymnast with routines is rejected,
    #     renaming works.
    team_url = reverse("admin:competition_team_change", args=[Team.objects.get(name="TV A").pk])
    data = add_rows(form_data(admin, team_url), "gymnasts", [{"name": "Hanna A", "gender": "W"}])
    assert admin.post(team_url, data).status_code == 302
    data = form_data(admin, team_url)
    data[f"gymnasts-{row_index(data, 'gymnasts', 'name', 'Anna A')}-DELETE"] = "on"
    assert admin.post(team_url, data).status_code == 200  # rejected with an error
    assert Gymnast.objects.filter(name="Anna A").exists()
    data = form_data(admin, team_url)
    data[f"gymnasts-{row_index(data, 'gymnasts', 'name', 'Berta A')}-name"] = "Berta Neumann"
    assert admin.post(team_url, data).status_code == 302
    assert Routine.objects.filter(gymnast__name="Berta Neumann").count() == 1

    # 15. Rotations 2 to 4 run the same way; the rotation selector shows the results up to
    #     the selected rotation and offers nothing beyond the latest published one. Ending
    #     rotation 4 does not publish it: the public keeps seeing rotation 3, without the best
    #     per apparatus, and closing is rejected until the organizer publishes the final results.
    all_judges = list(judges.values())
    totals = []
    for rotation in (2, 3, 4):
        assert Competition.objects.get().status.active_rotation == rotation
        play_rotation(all_judges)
        organizer.control("end_rotation", rotation=rotation)
        if rotation == 4:
            response = visitor.get("public_ranking", competition)
            assert response.context["rotation"] == 3
            assert visitor.ranking(competition, durchgang=4) == totals[-1]
            assert "Das Endergebnis folgt" in response.content.decode()
            assert "best" not in visitor.get("public_best", competition).context
            assert "Endergebnis veröffentlicht ist" in organizer.control("close")
            assert "Endergebnis ist veröffentlicht" in organizer.control("publish_final")
            assert visitor.get("public_best", competition).context["best"]
        response = visitor.get("public_ranking", competition)
        assert response.context["rotation"] == rotation
        assert list(response.context["rotation_choices"]) == list(range(1, rotation))
        assert visitor.ranking(competition, durchgang=rotation + 1) == visitor.ranking(competition)
        totals.append(visitor.ranking(competition))
    # In rotations 2-4 every team gets 2 routines of 11.00 per apparatus: 44.00 per apparatus pair.
    assert totals == [
        {"TV A": "90.50", "TV B": "65.00", "TV C": "56.00"},
        {"TV A": "134.50", "TV B": "109.00", "TV C": "100.00"},
        {"TV A": "178.50", "TV B": "153.00", "TV C": "144.00"},
    ]
    assert visitor.ranking(competition, durchgang=1) == {"TV A": "46.50", "TV B": "21.00", "TV C": "12.00"}
    assert visitor.ranking(competition, durchgang=2) == totals[0]
    shown = [
        cell.routine
        for team in visitor.get("public_individual", competition, durchgang=2).context["teams"]
        for section in team.sections for row in section.rows for cell in row.cells if cell.routine
    ]
    assert shown and all(routine.rotation <= 2 for routine in shown)
    assert len(shown) == sum(1 for routine in Routine.objects.all() if routine.rotation <= 2)

    # 17 (first half). Creating the next competition is rejected while this one is not closed.
    #     The admin does not even offer it (no dead end); the model rule stays as the safeguard.
    url = reverse("admin:competition_competition_add")
    assert admin.get(url).status_code == 403
    response = admin.post(url, {"name": "saarTURNier 2028", "date": "2028-03-12", "num_groups": 2})
    assert response.status_code == 403 and Competition.objects.count() == 1

    # 16. After the final results, the organizer closes the competition: it is read-only, and the
    #     judges panel logins no longer grant access.
    assert "archiviert" in organizer.control("close")
    competition = Competition.objects.get()
    assert competition.state == CompetitionState.ARCHIVED
    assert admin.post(change_url, {"name": "Umbenannt"}).status_code == 403
    response = admin.post(
        reverse("competition:save_cell"), {"gymnast": gymnast("Anna A").pk, "apparatus": "FX_W", "d": "3", "e": "9"}
    )
    assert response.status_code == 400  # no running competition: scores cannot change
    assert not admin.get(reverse("competition:scores")).context["running"]
    assert Routine.objects.get(gymnast__name="Anna A", apparatus="FX_W").execution == 8500
    assert floor_w.client.get(reverse("competition:tablet")).status_code == 302
    response = Client().post(
        reverse("competition:judge_login"),
        {"username": panels[(1, Gender.WOMEN)].user.username, "password": credentials[(1, Gender.WOMEN)]},
    )
    assert "abgeschlossenen Wettkampf" in response.content.decode()

    # 17. The next competition gets a new date; while it is in setup, the public views still
    #     default to the archived one and offer the new one in the competition selector.
    data = form_data(admin, url) | {"name": "saarTURNier 2028", "date": "2028-03-12", "num_groups": 2}
    response = admin.post(url, data)
    assert response.status_code == 302, response.content.decode()
    following = Competition.objects.get(name="saarTURNier 2028")
    assert following.teams.count() == 0 and following.judges_panels.count() == 4
    response = visitor.client.get(reverse("competition:public_index"))
    assert response["Location"] == reverse("competition:public_ranking", args=[competition.pk])
    response = visitor.get("public_ranking", following)
    assert {c.pk for c in response.context["competitions"]} == {competition.pk, following.pk}
    assert visitor.ranking(competition) == totals[-1]  # the archive still shows the final results
