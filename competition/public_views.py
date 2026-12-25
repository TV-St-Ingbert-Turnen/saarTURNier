"""Public views for visitors, no login (spec §2.1, §9.2–9.5).

Each competition has its own address (/wettkampf/<id>/...). The pages refresh every
10 seconds through htmx polling. Responses carry an ETag built from the published data,
so polls answer "304 Not Modified" without rendering while nothing changes.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import get_conditional_response, patch_cache_control

from competition import results, rules
from competition.models import Competition
from competition.rules import APPARATUS_PAIRS, PAIR_NUMBERS, CompetitionState, RotationState
from competition.views import ROTATION_STATE_LABELS

# ?ansicht= values of the competition selector -> URL names
PAGES = {
    "rangliste": "public_ranking",
    "einzel": "public_individual",
    "ablauf": "public_progress",
    "geraetebeste": "public_best",
}


def default_competition() -> Competition | None:
    """The competition that is not archived, once it has started; before that, the most recent
    archived one, so visitors keep seeing the last results during setup (§9.4)."""
    current = Competition.objects.current()
    if current is not None and current.state != CompetitionState.SETUP:
        return current
    archived = Competition.objects.filter(state=CompetitionState.ARCHIVED).order_by("-date", "-pk").first()
    return archived or current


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


# Part of every ETag, new for each server process: after a restart (e.g. an update that
# changes the pages) browsers get the new page instead of "not modified" for their old copy.
# With several worker processes this only costs a few extra full responses.
SERVER_INSTANCE = secrets.token_hex(4)


def _respond(request: HttpRequest, template: str, context: dict, etag: str) -> HttpResponse:
    etag = f'"{SERVER_INSTANCE}-{etag}"'
    response = get_conditional_response(request, etag=etag)
    if response is None:
        response = render(request, template, context)
        response["ETag"] = etag
    patch_cache_control(response, no_cache=True)  # always ask; the ETag makes asking cheap
    return response


def _context(request: HttpRequest, competition: Competition, page: str, latest: int) -> dict:
    rotation, rotation_value = results.selected_rotation(request.GET.get("durchgang", ""), latest)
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
        # These follow from state, ended rotations and final_published, which are in every ETag.
        "active_rotation": competition.status.active_rotation,
        "final_pending": competition.status.awaiting_final_publication,
        "final_published": competition.final_published,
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
    if column_value in results.PAIR_SLUGS:
        pairs = [results.PAIR_SLUGS[column_value]]
    else:
        pairs, column_value = list(PAIR_NUMBERS), ""
    if published.latest_rotation:
        context["teams"] = results.individual_results(published, context["rotation"], pairs)
    context.update(
        columns=len(pairs),
        column_value=column_value,
        column_choices=[(slug, APPARATUS_PAIRS[pair].label) for slug, pair in results.PAIR_SLUGS.items()],
    )
    etag = published.fingerprint("einzel", context["rotation"], column_value, _competitions_key())
    return _respond(request, "competition/public_individual.html", context, etag)


def best(request: HttpRequest, pk: int) -> HttpResponse:
    """The best per apparatus (§9.5); public only with the final results."""
    competition = get_object_or_404(Competition, pk=pk)
    published = results.load_published(competition)
    context = _context(request, competition, "geraetebeste", published.latest_rotation)
    if context["final_published"]:
        context["best"] = results.best_per_apparatus(published)
    etag = published.fingerprint("geraetebeste", _competitions_key())
    return _respond(request, "competition/public_best.html", context, etag)


@dataclass
class ProgressPair:
    label: str  # the apparatus pair, e.g. "Boden"
    group: str  # "Riege g" or "frei"
    teams: list[str]  # the teams of that group
    completed: bool


@dataclass
class ProgressRotation:
    number: int
    state: RotationState
    pairs: list[ProgressPair]  # in pair order 1-4

    @property
    def state_label(self) -> str:
        return ROTATION_STATE_LABELS[self.state]


def progress(request: HttpRequest, pk: int) -> HttpResponse:
    """Where the competition stands; also the schedule (§9.3). Shows no scores."""
    competition = get_object_or_404(Competition, pk=pk)
    status = competition.status
    groups: dict[int, list[str]] = {}
    for name, group in competition.teams.order_by("name").values_list("name", "group"):
        groups.setdefault(group, []).append(name)
    rotations = []
    for rotation in range(1, rules.NUM_ROTATIONS + 1):
        state = status.rotation_state(rotation)
        pairs = []
        for pair in PAIR_NUMBERS:
            group = rules.group_on_pair(competition.num_groups, rotation, pair)
            completed = group is not None and state == RotationState.ACTIVE and status.pair_completed(rotation, pair)
            pairs.append(ProgressPair(
                APPARATUS_PAIRS[pair].label, f"Riege {group}" if group else "frei", groups.get(group, []), completed
            ))
        rotations.append(ProgressRotation(rotation, state, pairs))
    context = _context(request, competition, "ablauf", status.latest_published_rotation)
    context.update(
        rotations=rotations,
        pair_labels=[APPARATUS_PAIRS[pair].label for pair in PAIR_NUMBERS],
        active_rotation=status.active_rotation,
    )
    etag_parts = (
        competition.pk, competition.name, str(competition.date), competition.state, competition.ended_rotations,
        competition.final_published, competition.completed_apparatus, sorted(groups.items(), key=lambda item: item[0] or 0), _competitions_key(),
    )
    return _respond(request, "competition/public_progress.html", context, results.fingerprint_of(etag_parts))
