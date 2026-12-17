from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class OrganizerAdmin(UserAdmin):
    """Organizer accounts only: the judges panels' logins are created by the system and
    managed on the competition page (spec §2.2)."""

    def get_queryset(self, request):
        return super().get_queryset(request).filter(judges_panel__isnull=True)
