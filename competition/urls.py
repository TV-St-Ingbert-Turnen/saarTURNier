from django.urls import path

from competition import views

app_name = "competition"

urlpatterns = [
    path("steuerung/", views.control, name="control"),
    path("steuerung/starten/", views.start, name="start"),
    path("steuerung/durchgang-beenden/", views.end_rotation, name="end_rotation"),
    path("steuerung/geraet/<str:apparatus>/oeffnen/", views.reopen_apparatus, name="reopen_apparatus"),
    path("steuerung/abschliessen/", views.close, name="close"),
    path("steuerung/uebungen/", views.scores, name="scores"),
    path("steuerung/uebungen/zelle/", views.save_cell, name="save_cell"),
]
