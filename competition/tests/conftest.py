"""Factories for database tests."""

from __future__ import annotations

import datetime
import itertools

import pytest

from competition import services
from competition.models import Competition, Gymnast, Judge, Team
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


def add_judges(competition: Competition) -> None:
    """Enter one judge for every judges panel, as needed to start (§7.1)."""
    for panel in competition.judges_panels.all():
        Judge.objects.create(panel=panel, name=f"Kampfrichter/in {next(_counter)}")


@pytest.fixture
def ready_competition(db) -> Competition:
    """2 groups, 2 teams, judges panels with judges, as in the walkthrough (§12)."""
    competition = make_competition(num_groups=2)
    services.sync_judges_panels(competition)
    make_team(competition, "TV A")
    make_team(competition, "TV B")
    add_judges(competition)
    return competition


@pytest.fixture
def running_competition(ready_competition) -> Competition:
    """The ready competition, started: rotation 1 is active."""
    return services.start_competition(ready_competition)
