"""What a judges panel's tablet shows (spec §2.2): the panel's apparatus in the active
rotation, and the teams of the group performing there with the panel's gymnasts."""

from __future__ import annotations

from dataclasses import dataclass, field

from competition import rules
from competition.models import Competition, JudgesPanel, Routine
from competition.rules import Apparatus, ApparatusState, Gender


@dataclass
class GymnastEntry:
    id: int
    name: str
    routine_id: str = ""
    d: str = ""
    e: str = ""
    nd: str = ""
    total: str = ""
    blocked: bool = False  # the team already has the maximum number of routines


@dataclass
class TeamEntry:
    id: int
    name: str
    count: int
    gymnasts: list[GymnastEntry] = field(default_factory=list)


@dataclass
class RouteStep:
    rotation: int
    apparatus: Apparatus | None
    current: bool


@dataclass
class NextStep:
    """Where the panel judges next (shown during a pause, after completing, and before the start)."""

    rotation: int
    apparatus: Apparatus
    group: int


@dataclass
class TabletState:
    panel: JudgesPanel
    competition: Competition
    rotation: int | None = None
    apparatus: Apparatus | None = None
    state: ApparatusState | None = None
    group: int | None = None
    teams: list[TeamEntry] = field(default_factory=list)
    route: list[RouteStep] = field(default_factory=list)
    next_step: NextStep | None = None

    @property
    def routines(self) -> int:
        """Routines entered on the panel's apparatus in this rotation, for the completion question."""
        return sum(team.count for team in self.teams)

    @property
    def editable(self) -> bool:
        return self.state == ApparatusState.OPEN

    @property
    def max_routines(self) -> int:
        return rules.MAX_ROUTINES_PER_TEAM_APPARATUS


def _comma(value: int) -> str:
    """Scores on the tablet use the decimal comma, as judges type them (both are accepted)."""
    return rules.format_score(value).replace(".", ",")


def tablet_state(panel: JudgesPanel) -> TabletState:
    competition = Competition.objects.get(pk=panel.competition_id)
    status = competition.status
    gender = Gender(panel.gender)
    view = TabletState(panel=panel, competition=competition)
    view.route = [
        RouteStep(
            rotation,
            rules.panel_apparatus(competition.num_groups, panel.pair_number, gender, rotation),
            rotation == status.active_rotation,
        )
        for rotation in range(1, rules.NUM_ROTATIONS + 1)
    ]
    rotation = status.active_rotation
    if rotation is not None or competition.is_setup:
        first = rotation + 1 if rotation is not None else 1
        step = next((s for s in view.route if s.rotation >= first and s.apparatus is not None), None)
        if step is not None:
            group = rules.group_on_pair(competition.num_groups, step.rotation, step.apparatus.pair)
            view.next_step = NextStep(step.rotation, step.apparatus, group)
    if rotation is None:
        return view
    view.rotation = rotation
    apparatus = rules.panel_apparatus(competition.num_groups, panel.pair_number, gender, rotation)
    if apparatus is None:
        return view
    view.apparatus = apparatus
    view.state = status.apparatus_state(rotation, apparatus)
    view.group = rules.group_on_pair(competition.num_groups, rotation, apparatus.pair)

    routines = {
        r.gymnast_id: r
        for r in Routine.objects.filter(gymnast__team__competition=competition, apparatus=apparatus.value)
    }
    for team in competition.teams.filter(group=view.group).order_by("name").prefetch_related("gymnasts"):
        gymnasts = sorted((g for g in team.gymnasts.all() if g.gender == gender), key=lambda g: g.name)
        count = sum(1 for g in gymnasts if g.pk in routines)
        entry = TeamEntry(team.pk, team.name, count)
        for gymnast in gymnasts:
            routine = routines.get(gymnast.pk)
            item = GymnastEntry(gymnast.pk, gymnast.name)
            if routine is not None:
                item.routine_id = str(routine.pk)
                item.d = _comma(routine.difficulty)
                item.e = _comma(routine.execution)
                item.nd = _comma(routine.neutral)
                item.total = _comma(routine.total)
            else:
                item.blocked = count >= rules.MAX_ROUTINES_PER_TEAM_APPARATUS
            entry.gymnasts.append(item)
        view.teams.append(entry)
    return view
