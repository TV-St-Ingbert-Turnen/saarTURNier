"""A whole competition with three rotation groups, judged through the tablets (§2.2, §3.2, §7).

With three groups one apparatus pair is idle in each rotation, every judges panel pair
covers a single apparatus pair (4 pairs, 8 panels), and every panel has one pause.
"""

from __future__ import annotations

import json
import uuid

import pytest
from django.test import Client
from django.urls import reverse

from competition import rules, services
from competition.models import Competition, Gymnast, Routine
from competition.rules import Apparatus, CompetitionState, Gender
from competition.tests.conftest import add_judges, make_competition, make_gymnast, make_team

pytestmark = pytest.mark.django_db


def _submit(client: Client, gymnast, apparatus: Apparatus, rotation: int, execution: str):
    data = {"op": "save", "id": str(uuid.uuid4()), "gymnast": gymnast.pk, "apparatus": apparatus.value,
            "rotation": rotation, "d": "3", "e": execution, "nd": ""}
    return client.post(reverse("competition:judge_submit"), json.dumps(data), content_type="application/json")


def test_three_groups_run_fairly_from_start_to_archive():
    competition = make_competition(num_groups=3)
    services.sync_judges_panels(competition)
    teams = [make_team(competition, f"TV {name}") for name in "ABCDEF"]
    for team in teams:
        for i in range(4):
            make_gymnast(team, Gender.WOMEN, f"{team.name} Turnerin {i}")
            make_gymnast(team, Gender.MEN, f"{team.name} Turner {i}")
    services.distribute_teams(competition)
    add_judges(competition)

    panels = list(competition.judges_panels.all())
    assert len(panels) == 8  # 4 judges panel pairs
    tablets = {}
    for panel in panels:
        tablets[panel.pk] = Client()
        tablets[panel.pk].force_login(panel.user)

    competition = services.start_competition(competition)
    groups = {team.pk: team.group for team in competition.teams.all()}
    assert sorted(groups.values()) == [1, 1, 2, 2, 3, 3]
    judged_by: dict[Apparatus, set[int]] = {}
    pauses = {panel.pk: 0 for panel in panels}

    for rotation in range(1, 5):
        idle = [pair for pair in rules.PAIR_NUMBERS if rules.group_on_pair(3, rotation, pair) is None]
        assert len(idle) == 1  # one apparatus pair rests, never a group
        for panel in panels:
            client = tablets[panel.pk]
            view = client.get(reverse("competition:tablet")).context["view"]
            if view.apparatus is None:
                pauses[panel.pk] += 1
                assert "Pause" in client.get(reverse("competition:tablet")).content.decode()
                continue
            judged_by.setdefault(view.apparatus, set()).add(panel.pk)
            assert view.apparatus.pair not in idle
            # The panel sees exactly the teams of the group on its apparatus pair
            assert {t.id for t in view.teams} == {pk for pk, g in groups.items() if g == view.group}
            # ... and cannot score any other apparatus
            other = next(a for a in Apparatus if a != view.apparatus and a.gender == view.apparatus.gender)
            stranger = competition.teams.get(pk=view.teams[0].id).gymnasts.filter(gender=other.gender).first()
            assert _submit(client, stranger, other, rotation, "8").status_code == 422
            for team in view.teams:
                for k, gymnast in enumerate(team.gymnasts[:3]):
                    response = _submit(client, Gymnast.objects.get(pk=gymnast.id), view.apparatus, rotation, f"{7 + k}")
                    assert response.status_code == 200, response.content
            assert client.post(reverse("competition:judge_complete"),
                               {"apparatus": view.apparatus.value, "rotation": rotation}).status_code == 302
        competition = Competition.objects.get(pk=competition.pk)
        assert competition.status.ready_to_end
        competition = services.end_rotation(competition, expected_rotation=rotation)

    # Fairness: every apparatus was judged by one panel only, and every panel paused once
    assert set(judged_by) == set(Apparatus)
    assert all(len(panel_ids) == 1 for panel_ids in judged_by.values())
    assert set(pauses.values()) == {1}

    # Every team performed on all 8 apparatus; the best 2 of 3 count (3+9 and 3+8 = 23.00 per apparatus)
    for team in teams:
        assert {r.apparatus for r in Routine.objects.filter(gymnast__team=team)} == {a.value for a in Apparatus}
    competition = services.publish_final(competition)  # rotation 4 is public only now
    rows = Client().get(reverse("competition:public_ranking", args=[competition.pk])).context["rows"]
    assert {row.total for row in rows} == {"184.00"}  # 8 apparatus x 23.00
    assert all(total == "46.00" for row in rows for total in row.pair_totals)

    competition = services.close_competition(competition)
    assert competition.state == CompetitionState.ARCHIVED
