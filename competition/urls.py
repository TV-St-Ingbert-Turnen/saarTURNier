from django.contrib.auth.views import LogoutView
from django.urls import path, reverse_lazy

from competition import judge_views, public_views, views

app_name = "competition"

urlpatterns = [
    # Public views (no login)
    path("", public_views.index, name="public_index"),
    path("wettkampf/<int:pk>/", public_views.ranking, name="public_ranking"),
    path("wettkampf/<int:pk>/einzel/", public_views.individual, name="public_individual"),
    path("wettkampf/<int:pk>/ablauf/", public_views.progress, name="public_progress"),
    path("wettkampf/<int:pk>/geraetebeste/", public_views.best, name="public_best"),
    # Organizer control
    path("steuerung/", views.control, name="control"),
    path("steuerung/starten/", views.start, name="start"),
    path("steuerung/durchgang-beenden/", views.end_rotation, name="end_rotation"),
    path("steuerung/geraet/<str:apparatus>/abschliessen/", views.complete_apparatus, name="complete_apparatus"),
    path("steuerung/geraet/<str:apparatus>/oeffnen/", views.reopen_apparatus, name="reopen_apparatus"),
    path("steuerung/endergebnis/", views.publish_final, name="publish_final"),
    path("steuerung/abschliessen/", views.close, name="close"),
    path("steuerung/mannschaftswertung/", views.ranking, name="ranking"),
    path("steuerung/einzelergebnisse/", views.scores, name="scores"),
    path("steuerung/einzelergebnisse/zelle/", views.save_cell, name="save_cell"),
    path("steuerung/geraetebeste/", views.best, name="best"),
    # Judges panel tablet
    path("kampfgericht/", judge_views.tablet_page, name="tablet"),
    path("kampfgericht/anmelden/", judge_views.JudgeLoginView.as_view(), name="judge_login"),
    path("kampfgericht/qr/<str:token>/", judge_views.qr_login, name="judge_qr"),
    path(
        "kampfgericht/abmelden/",
        LogoutView.as_view(next_page=reverse_lazy("competition:judge_login")),
        name="judge_logout",
    ),
    path("kampfgericht/wertung/", judge_views.submit, name="judge_submit"),
    path("kampfgericht/abschliessen/", judge_views.complete, name="judge_complete"),
]
