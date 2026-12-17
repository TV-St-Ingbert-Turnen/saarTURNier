"""The judges panel tablet (spec §2.2, §10).

Judges log in with their panel's login. The tablet page shows the panel's apparatus
in the active rotation; scores are sent as JSON from an offline queue on the tablet
(static/competition/tablet.js), so every submission may arrive more than once.
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.core import signing
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.http import require_POST

from competition import rules, services, tablet
from competition.models import JudgesPanel
from competition.rules import Apparatus, CompetitionState, RuleViolation, ScoreField

LOGIN_URL = reverse_lazy("competition:judge_login")


def _panel_of(user) -> JudgesPanel | None:
    if not user.is_authenticated:
        return None
    return JudgesPanel.objects.select_related("competition").filter(user=user).first()


class JudgeLoginForm(AuthenticationForm):
    """Only judges panel logins of a competition that is not archived (§2.2)."""

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        panel = _panel_of(user)
        if panel is None:
            raise forms.ValidationError("Das ist kein Login eines Kampfgerichts.", code="no_panel")
        if panel.competition.state == CompetitionState.ARCHIVED:
            raise forms.ValidationError("Dieser Login gilt nur für einen abgeschlossenen Wettkampf.", code="archived")


# --- QR login -----------------------------------------------------------------
# The login slip carries a QR code with a signed link. It is as secret as the password
# printed next to it, and stops working when the panel gets a new password, because it
# includes a hash of the stored password.

QR_SALT = "saarturnier.judge-qr"


def _password_fingerprint(user) -> str:
    return salted_hmac(QR_SALT, user.password, algorithm="sha256").hexdigest()[:24]


def qr_token(user) -> str:
    return signing.dumps({"u": user.pk, "p": _password_fingerprint(user)}, salt=QR_SALT, compress=True)


def _qr_user(token: str):
    """The panel login a QR token belongs to, or None if it is invalid or outdated."""
    try:
        data = signing.loads(token, salt=QR_SALT)
    except signing.BadSignature:
        return None
    user = get_user_model().objects.filter(pk=data.get("u")).first()
    if user is None or not user.is_active or not constant_time_compare(data.get("p", ""), _password_fingerprint(user)):
        return None
    panel = _panel_of(user)
    if panel is None or panel.competition.state == CompetitionState.ARCHIVED:
        return None
    return user


def qr_login(request: HttpRequest, token: str) -> HttpResponse:
    """Log a tablet in from the QR code on its login slip: one tap on "Anmelden".

    Opening the link only shows the question; logging in needs the POST, so that link
    previews and scanners that open the address do not log anybody in.
    """
    user = _qr_user(token)
    if user is not None and request.method == "POST":
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return redirect("competition:tablet")
    return render(request, "competition/judge_qr.html", {"panel": _panel_of(user) if user else None})


class JudgeLoginView(LoginView):
    template_name = "competition/judge_login.html"
    authentication_form = JudgeLoginForm
    redirect_authenticated_user = False

    def get_default_redirect_url(self):
        return str(reverse_lazy("competition:tablet"))


def judges_panel_required(view):
    """Let only judges panels of a competition that is not archived through.

    Page requests are sent to the login; background requests (htmx polling, JSON)
    get 401, so that the tablet can show "please log in again" and keep its queue.
    """

    @wraps(view)
    def wrapper(request: HttpRequest, *args, **kwargs):
        background = request.headers.get("HX-Request") or request.content_type == "application/json"
        panel = _panel_of(request.user)
        if panel is not None and panel.competition.state == CompetitionState.ARCHIVED:
            logout(request)
            panel = None
            if not background:
                messages.error(request, "Der Wettkampf ist abgeschlossen; dieser Login gilt nicht mehr.")
        if panel is None:
            if background:
                return JsonResponse({"error": "Bitte neu anmelden."}, status=401)
            return redirect(f"{LOGIN_URL}?next={request.path}")
        request.panel = panel
        return view(request, *args, **kwargs)

    return wrapper


TABLET_SEEN_INTERVAL = timedelta(seconds=5)  # write at most this often while nothing changes


def _record_tablet(panel: JudgesPanel, unsent: str) -> None:
    """Note that the panel's tablet is online, and how many scores it still holds (§10)."""
    now = timezone.now()
    fields: dict = {}
    if unsent.isdigit() and min(int(unsent), 999) != panel.tablet_unsent:
        fields["tablet_unsent"] = min(int(unsent), 999)
    if fields or panel.tablet_seen is None or now - panel.tablet_seen >= TABLET_SEEN_INTERVAL:
        JudgesPanel.objects.filter(pk=panel.pk).update(tablet_seen=now, **fields)


@judges_panel_required
def tablet_page(request: HttpRequest) -> HttpResponse:
    _record_tablet(request.panel, request.GET.get("unsent", ""))
    return render(request, "competition/tablet.html", {"view": tablet.tablet_state(request.panel)})


def _score(data: dict, name: str, score_field: ScoreField, required: bool = True) -> int:
    text = str(data.get(name) or "").strip()
    if not text:
        if required:
            raise RuleViolation(f"{score_field} fehlt.")
        return 0
    return rules.parse_score(text, score_field)


@require_POST
@judges_panel_required
def submit(request: HttpRequest) -> JsonResponse:
    """One queued submission from the tablet: {op, id, gymnast, apparatus, rotation, d, e, nd}."""
    try:
        data = json.loads(request.body)
        operation = data.get("op")
        apparatus = Apparatus(data.get("apparatus"))
        gymnast_id = int(data.get("gymnast"))
        rotation = int(data.get("rotation"))
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "Ungültige Übermittlung."}, status=400)
    try:
        if operation == "save":
            routine = services.judge_save_routine(
                request.panel,
                routine_id=uuid.UUID(str(data.get("id"))),
                gymnast_id=gymnast_id,
                apparatus=apparatus,
                rotation=rotation,
                difficulty=_score(data, "d", ScoreField.DIFFICULTY),
                execution=_score(data, "e", ScoreField.EXECUTION),
                neutral=_score(data, "nd", ScoreField.NEUTRAL, required=False),
            )
            return JsonResponse({"ok": True, "id": str(routine.pk), "total": rules.format_score(routine.total)})
        if operation == "delete":
            services.judge_delete_routine(request.panel, gymnast_id=gymnast_id, apparatus=apparatus, rotation=rotation)
            return JsonResponse({"ok": True})
    except ValueError:
        return JsonResponse({"error": "Ungültige Übermittlung."}, status=400)
    except RuleViolation as error:
        return JsonResponse({"error": str(error)}, status=422)
    return JsonResponse({"error": "Unbekannte Aktion."}, status=400)


@require_POST
@judges_panel_required
def complete(request: HttpRequest) -> HttpResponse:
    """Mark the panel's apparatus as completed (§6.1)."""
    try:
        apparatus = Apparatus(request.POST.get("apparatus", ""))
        rotation = int(request.POST.get("rotation", ""))
        services.judge_complete_apparatus(request.panel, apparatus, rotation)
    except ValueError:
        messages.error(request, "Ungültige Anfrage.")
    except RuleViolation as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"{apparatus.label} ist abgeschlossen. Vielen Dank!")
    return redirect("competition:tablet")
