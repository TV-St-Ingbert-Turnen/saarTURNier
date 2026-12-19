"""The admin site for organizers: the competition comes first (§2.3)."""

from django.contrib import admin
from django.contrib.admin.apps import AdminConfig

# Models of the competition app in display order; the competition is the central entity.
COMPETITION_MODEL_ORDER = ["Competition", "Team", "JudgesPanel", "Routine"]


class SaarTurnierAdminSite(admin.AdminSite):
    site_header = "saarTURNier"
    site_title = "saarTURNier"
    index_title = "Verwaltung"
    site_url = None  # Django's generic "Website anzeigen" link; base_site.html links Steuerung and the public views instead
    index_template = "admin/saarturnier_index.html"  # the current competition above the model list

    def index(self, request, extra_context=None):
        from competition.models import Competition  # the app registry is ready only after setup

        competition = Competition.objects.current() or Competition.objects.order_by("-date", "-pk").first()
        return super().index(request, {**(extra_context or {}), "current_competition": competition})

    def get_app_list(self, request, app_label=None):
        app_list = super().get_app_list(request, app_label)
        app_list.sort(key=lambda app: app["app_label"] != "competition")
        for app in app_list:
            if app["app_label"] == "competition":
                app["models"].sort(key=_model_position)
        return app_list


def _model_position(model: dict) -> int:
    name = model["object_name"]
    return COMPETITION_MODEL_ORDER.index(name) if name in COMPETITION_MODEL_ORDER else len(COMPETITION_MODEL_ORDER)


class SaarTurnierAdminConfig(AdminConfig):
    default_site = "config.admin_site.SaarTurnierAdminSite"
