"""Public views for visitors, no login (spec §2.1, §9.2–9.4).

Each competition has its own address (/wettkampf/<id>/...). The pages refresh every
10 seconds through htmx polling. Responses carry an ETag built from the published data,
so polls answer "304 Not Modified" without rendering while nothing changes.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import get_conditional_response, patch_cache_control

from competition import results, rules
from competition.models import Competition
from competition.rules import APPARATUS_PAIRS, PAIR_NUMBERS, RESULT_COLUMNS, CompetitionState, RotationState
from competition.views import ROTATION_STATE_LABELS

# ?ansicht= values of the competition selector -> URL names
PAGES = {"rangliste": "public_ranking", "einzel": "public_individual", "ablauf": "public_progress"}


def default_competition() -> Competition | None:
    """The competition that is not archived; else the most recent archived one (§9.4)."""
    return (
        Competition.objects.current()
        or Competition.objects.filter(state=CompetitionState.ARCHIVED).order_by("-date", "-pk").first()
    )


def index(request: HttpRequest) -> HttpResponse:
    """Start page and target of the competition selector: redirects to a competition's page."""
    value = request.GET.get("wettkampf", "")
    competition = Competition.objects.filter(pk=value).first() if value.isdigit() else default_competition()
    if competition is None:
        if value:
            raise Http404
        return render(request, "competition/public_empty.html")
    page = PAGES.get(request.GET.get("ansicht", ""), "public_ranking")
    return redirect(f"competition:{page}", competition.pk)


def _selected_rotation(request: HttpRequest, latest: int) -> tuple[int, str]:
    """The rotation selector (§9.2): default and maximum is the latest published rotation.
    Returns the rotation and the URL value ("" while following the latest one)."""
    value = request.GET.get("durchgang", "")
    if value.isdigit() and 1 <= int(value) < latest:
        return int(value), value
    return latest, ""


def _respond(request: HttpRequest, template: str, context: dict, etag: str) -> HttpResponse:
    etag = f'"{etag}"'
    response = get_conditional_response(request, etag=etag)
    if response is None:
        response = render(request, template, context)
        response["ETag"] = etag
    patch_cache_control(response, no_cache=True)  # always ask; the ETag makes asking cheap
    return response


def _context(request: HttpRequest, competition: Competition, page: str, latest: int) -> dict:
    rotation, rotation_value = _selected_rotation(request, latest)
    return {
        "competition": competition,
        "competitions": Competition.objects.order_by("-date", "-pk"),
        "page": page,
        "latest_rotation": latest,
        "rotation": rotation,
        "rotation_value": rotation_value,
        "rotation_choices": range(1, latest),  # the latest one is the "" option
        "rotation_query": f"?durchgang={rotation_value}" if rotation_value else "",
        "archived": competition.state == CompetitionState.ARCHIVED,
    }


def _competitions_key() -> list:
    return list(Competition.objects.order_by("-date", "-pk").values_list("pk", "name", "date", "state"))


def ranking(request: HttpRequest, pk: int) -> HttpResponse:
    competition = get_object_or_404(Competition, pk=pk)
    published = results.load_published(competition)
    context = _context(request, competition, "rangliste", published.latest_rotation)
    if published.latest_rotation:
        context["rows"] = results.ranking(published, context["rotation"])
    context["pair_labels"] = [APPARATUS_PAIRS[pair].label for pair in PAIR_NUMBERS]
    etag = published.fingerprint("rangliste", context["rotation"], _competitions_key())
    return _respond(request, "competition/public_ranking.html", context, etag)


def individual(request: HttpRequest, pk: int) -> HttpResponse:
    competition = get_object_or_404(Competition, pk=pk)
    published = results.load_published(competition)
    context = _context(request, competition, "einzel", published.latest_rotation)
    column_value = request.GET.get("geraet", "")
    columns = (
        [results.COLUMN_SLUGS.index(column_value)]
        if column_value in results.COLUMN_SLUGS
        else list(range(len(RESULT_COLUMNS)))
    )
    if column_value not in results.COLUMN_SLUGS:
        column_value = ""
    if published.latest_rotation:
        context["teams"] = results.individual_results(published, context["rotation"], columns)
    context.update(
        column_names=[RESULT_COLUMNS[c][0] for c in columns],
        column_value=column_value,
        column_choices=list(zip(results.COLUMN_SLUGS, (name for name, _ in RESULT_COLUMNS))),
    )
    etag = published.fingerprint("einzel", context["rotation"], column_value, _competitions_key())
    return _respond(request, "competition/public_individual.html", context, etag)


@dataclass
class ProgressRotation:
    number: int
    state: RotationState
    pairs: list[tuple[str, bool]]  # per apparatus pair: ("Riege g" or "frei", completed)

    @property
    def state_label(self) -> str:
        return ROTATION_STATE_LABELS[self.state]


def progress(request: HttpRequest, pk: int) -> HttpResponse:
    """Where the competition stands; also the schedule (§9.3). Shows no scores."""
    competition = get_object_or_404(Competition, pk=pk)
    status = competition.status
    rotations = []
    for rotation in range(1, rules.NUM_ROTATIONS + 1):
        state = status.rotation_state(rotation)
        pairs = []
        for pair in PAIR_NUMBERS:
            group = rules.group_on_pair(competition.num_groups, rotation, pair)
            completed = group is not None and state == RotationState.ACTIVE and status.pair_completed(rotation, pair)
            pairs.append((f"Riege {group}" if group else "frei", completed))
        rotations.append(ProgressRotation(rotation, state, pairs))
    groups: dict[int, list[str]] = {}
    for name, group in competition.teams.order_by("name").values_list("name", "group"):
        groups.setdefault(group, []).append(name)
    context = _context(request, competition, "ablauf", status.latest_published_rotation)
    context.update(
        rotations=rotations,
        pair_labels=[APPARATUS_PAIRS[pair].label for pair in PAIR_NUMBERS],
        groups=sorted((group, names) for group, names in groups.items() if group is not None),
        active_rotation=status.active_rotation,
    )
    etag_parts = (
        competition.pk, competition.name, str(competition.date), competition.state, competition.ended_rotations,
        competition.completed_apparatus, context["groups"], _competitions_key(),
    )
    return _respond(request, "competition/public_progress.html", context, results.fingerprint_of(etag_parts))
