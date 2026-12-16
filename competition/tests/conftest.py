"""Factories for database tests."""

from __future__ import annotations

import datetime
import itertools

import pytest
from django.contrib.auth import get_user_model

from competition.models import Competition, Gymnast, JudgesPanel, JudgesPanelPair, PanelPairAssignment, Team
from competition.rules import Gender

_counter = itertools.count(1)


def make_competition(num_groups: int = 2, **fields) -> Competition:
    fields.setdefault("name", "saarTURNier")
    fields.setdefault("date", datetime.date(2027, 3, 14))
    return Competition.objects.create(num_groups=num_groups, **fields)


def make_team(competition: Competition, name: str | None = None, group: int | None = None) -> Team:
    return Team.objects.create(competition=competition, name=name or f"Team {next(_counter)}", group=group)


def make_gymnast(team: Team, gender: Gender = Gender.WOMEN, name: str | None = None) -> Gymnast:
    return Gymnast.objects.create(team=team, gender=gender, name=name or f"Person {next(_counter)}")


def make_panel(competition: Competition, gender: Gender) -> JudgesPanel:
    number = next(_counter)
    user = get_user_model().objects.create_user(f"panel{number}", password="x")
    return JudgesPanel.objects.create(competition=competition, name=f"KG {number}", gender=gender, user=user)


def make_panel_pair(competition: Competition) -> JudgesPanelPair:
    return JudgesPanelPair.objects.create(
        competition=competition,
        name=f"Paar {next(_counter)}",
        women_panel=make_panel(competition, Gender.WOMEN),
        men_panel=make_panel(competition, Gender.MEN),
    )


def assign(competition: Competition, apparatus_pair: int, panel_pair: JudgesPanelPair) -> None:
    PanelPairAssignment.objects.create(
        competition=competition, apparatus_pair=apparatus_pair, panel_pair=panel_pair
    )


@pytest.fixture
def ready_competition(db) -> Competition:
    """2 groups, 2 teams, 2 judges panel pairs assigned as in the walkthrough (§12)."""
    competition = make_competition(num_groups=2)
    make_team(competition, "TV A")
    make_team(competition, "TV B")
    first, second = make_panel_pair(competition), make_panel_pair(competition)
    assign(competition, 1, first)
    assign(competition, 3, first)
    assign(competition, 2, second)
    assign(competition, 4, second)
    return competition
