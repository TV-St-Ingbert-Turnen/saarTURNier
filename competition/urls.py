from django.contrib.auth.views import LogoutView
from django.urls import path, reverse_lazy

from competition import judge_views, views

app_name = "competition"

urlpatterns = [
    path("steuerung/", views.control, name="control"),
    path("steuerung/starten/", views.start, name="start"),
    path("steuerung/durchgang-beenden/", views.end_rotation, name="end_rotation"),
    path("steuerung/geraet/<str:apparatus>/oeffnen/", views.reopen_apparatus, name="reopen_apparatus"),
    path("steuerung/abschliessen/", views.close, name="close"),
    path("steuerung/uebungen/", views.scores, name="scores"),
    path("steuerung/uebungen/zelle/", views.save_cell, name="save_cell"),
    # Judges panel tablet
    path("kampfgericht/", judge_views.tablet_page, name="tablet"),
    path("kampfgericht/anmelden/", judge_views.JudgeLoginView.as_view(), name="judge_login"),
    path(
        "kampfgericht/abmelden/",
        LogoutView.as_view(next_page=reverse_lazy("competition:judge_login")),
        name="judge_logout",
    ),
    path("kampfgericht/wertung/", judge_views.submit, name="judge_submit"),
    path("kampfgericht/abschliessen/", judge_views.complete, name="judge_complete"),
]
