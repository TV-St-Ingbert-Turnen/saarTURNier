"""Admin screens for organizers: competition setup (§2.3).

Setup data (teams, groups, judges panel pairs and their assignment) is editable
only during setup; team members stay editable while the competition runs;
archived competitions are read-only (§1, §7.1). The rules themselves are
checked in the models' clean() methods and in rules.py.
"""

from __future__ import annotations

from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model, password_validation
from django.db import transaction
from django.forms.models import BaseInlineFormSet
from django.utils.html import format_html, format_html_join

from competition import rules, services
from competition.models import (
    Competition,
    Gymnast,
    JudgesPanel,
    JudgesPanelPair,
    PanelPairAssignment,
    Routine,
    Team,
)
from competition.rules import APPARATUS_PAIRS, RuleViolation, ScoreField

User = get_user_model()


def _editable(competition: Competition | None) -> bool:
    return competition is None or not competition.is_archived


def _in_setup(competition: Competition | None) -> bool:
    return competition is None or competition.is_setup


class CurrentCompetitionMixin:
    """Offer only the competition that is not archived when creating objects."""

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "competition":
            kwargs["queryset"] = Competition.objects.not_archived()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


# --- Competition --------------------------------------------------------------


class TeamInline(admin.TabularInline):
    model = Team
    fields = ["name", "group"]
    extra = 0
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_delete_permission(request, obj)


class AssignmentFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        assignment = {
            form.cleaned_data["apparatus_pair"]: form.cleaned_data["panel_pair"].pk
            for form in self.forms
            if form.cleaned_data.get("apparatus_pair") and form.cleaned_data.get("panel_pair")
            and not form.cleaned_data.get("DELETE")
        }
        # Missing pairs are allowed during setup; they block the start instead (§7.1).
        problems = [
            problem
            for problem in rules.validate_panel_pair_assignment(self.instance.num_groups, assignment)
            if "kein Kampfrichterpaar" not in problem
        ]
        if problems:
            raise forms.ValidationError(problems)


class PanelPairAssignmentInline(admin.TabularInline):
    model = PanelPairAssignment
    formset = AssignmentFormSet
    fields = ["apparatus_pair", "panel_pair"]
    extra = 0
    max_num = len(APPARATUS_PAIRS)
    verbose_name_plural = "Zuordnung der Kampfrichterpaare zu Gerätepaaren"

    def get_formset(self, request, obj=None, **kwargs):
        self._competition = obj
        return super().get_formset(request, obj, **kwargs)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "panel_pair":
            competition = getattr(self, "_competition", None)
            kwargs["queryset"] = JudgesPanelPair.objects.filter(competition=competition)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_add_permission(self, request, obj=None):
        return obj is not None and obj.is_setup and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_delete_permission(request, obj)


@admin.register(Competition)
class CompetitionAdmin(admin.ModelAdmin):
    list_display = ["name", "date", "num_groups", "state"]
    list_filter = ["state"]
    readonly_fields = ["state", "progress", "readiness", "routes"]
    inlines = [TeamInline, PanelPairAssignmentInline]
    actions = ["distribute_teams"]

    def get_fieldsets(self, request, obj=None):
        main = ("name", "date", "num_groups")
        if obj is None:
            return [(None, {"fields": main})]
        return [
            (None, {"fields": main}),
            ("Stand", {"fields": ["state", "progress", "readiness", "routes"]}),
        ]

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None and not obj.is_setup:
            fields.append("num_groups")
        return fields

    def has_change_permission(self, request, obj=None):
        return _editable(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change and "num_groups" in form.changed_data:
            services.distribute_teams(obj)
            self.message_user(request, "Die Mannschaften wurden neu auf die Riegen verteilt.")

    @admin.display(description="Durchgänge")
    def progress(self, obj):
        status = obj.status
        labels = {"PENDING": "ausstehend", "ACTIVE": "aktiv", "COMPLETED": "beendet"}
        return ", ".join(
            f"{rotation}: {labels[status.rotation_state(rotation)]}"
            for rotation in range(1, rules.NUM_ROTATIONS + 1)
        )

    @admin.display(description="Startbereit")
    def readiness(self, obj):
        if not obj.is_setup:
            return "Der Wettkampf wurde gestartet."
        problems = services.setup_problems(obj)
        if not problems:
            return "Ja"
        return format_html("<ul>{}</ul>", format_html_join("", "<li>{}</li>", ((p,) for p in problems)))

    @admin.display(description="Wege der Kampfrichterpaare")
    def routes(self, obj):
        routes = services.panel_pair_routes(obj)
        if not routes:
            return "Noch keine Kampfrichterpaare."
        rows = (
            (
                name,
                ", ".join(
                    f"D{rotation}: {APPARATUS_PAIRS[pair].label if pair else 'frei'}"
                    for rotation, pair in route.items()
                ),
            )
            for name, route in routes.items()
        )
        return format_html("<ul>{}</ul>", format_html_join("", "<li>{}: {}</li>", rows))

    @admin.action(description="Mannschaften automatisch auf Riegen verteilen")
    def distribute_teams(self, request, queryset):
        for competition in queryset:
            try:
                services.distribute_teams(competition)
            except RuleViolation as error:
                self.message_user(request, f"{competition}: {error}", messages.ERROR)
            else:
                self.message_user(request, f"{competition}: Mannschaften wurden verteilt.")


# --- Teams and team members ----------------------------------------------------


class GymnastInline(admin.TabularInline):
    model = Gymnast
    fields = ["name", "gender"]
    extra = 0

    def has_add_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_delete_permission(request, obj)


@admin.register(Team)
class TeamAdmin(CurrentCompetitionMixin, admin.ModelAdmin):
    list_display = ["name", "group", "competition"]
    list_filter = ["competition", "group"]
    search_fields = ["name"]
    inlines = [GymnastInline]

    def get_readonly_fields(self, request, obj=None):
        # Team members stay editable while the competition runs (§4.1); the team itself does not.
        if obj is not None and not obj.competition.is_setup:
            return ["competition", "name", "group"]
        return []

    def has_change_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _in_setup(obj and obj.competition) and super().has_delete_permission(request, obj)


# --- Judges panels -----------------------------------------------------------


class JudgesPanelForm(forms.ModelForm):
    """Creates the panel's login together with the panel, and can reset its password."""

    username = forms.CharField(label="Benutzername")
    password = forms.CharField(
        label="Passwort",
        widget=forms.PasswordInput(render_value=False),
        required=False,
        help_text="Beim Bearbeiten leer lassen, um das Passwort nicht zu ändern.",
    )

    class Meta:
        model = JudgesPanel
        fields = ["competition", "name", "gender"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.user_id:
            self.fields["username"].initial = self.instance.user.username
        else:
            self.fields["password"].required = True
            self.fields["password"].help_text = ""

    def clean_username(self):
        username = self.cleaned_data["username"]
        others = User.objects.filter(username=username)
        if self.instance.user_id:
            others = others.exclude(pk=self.instance.user_id)
        if others.exists():
            raise forms.ValidationError("Dieser Benutzername ist schon vergeben.")
        return username

    def clean_password(self):
        password = self.cleaned_data["password"]
        if password:
            password_validation.validate_password(password, self.instance.user if self.instance.user_id else None)
        return password

    @transaction.atomic
    def save(self, commit=True):
        panel = super().save(commit=False)
        user = panel.user if panel.user_id else User()
        user.username = self.cleaned_data["username"]
        user.is_staff = False
        if self.cleaned_data["password"]:
            user.set_password(self.cleaned_data["password"])
        user.save()
        panel.user = user
        if commit:
            panel.save()
        return panel


@admin.register(JudgesPanel)
class JudgesPanelAdmin(CurrentCompetitionMixin, admin.ModelAdmin):
    form = JudgesPanelForm
    list_display = ["name", "gender", "competition", "login"]
    list_filter = ["competition", "gender"]

    @admin.display(description="Login")
    def login(self, obj):
        return obj.user.username

    def has_change_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _in_setup(obj and obj.competition) and super().has_delete_permission(request, obj)

    def delete_model(self, request, obj):
        obj.user.delete()  # deletes the panel too

    def delete_queryset(self, request, queryset):
        User.objects.filter(judges_panel__in=queryset).delete()


@admin.register(JudgesPanelPair)
class JudgesPanelPairAdmin(CurrentCompetitionMixin, admin.ModelAdmin):
    list_display = ["name", "women_panel", "men_panel", "competition"]
    list_filter = ["competition"]

    def has_change_permission(self, request, obj=None):
        return _in_setup(obj and obj.competition) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _in_setup(obj and obj.competition) and super().has_delete_permission(request, obj)


# --- Routines ----------------------------------------------------------------


class RoutineForm(forms.ModelForm):
    """Scores are typed as points ("8,75") and stored in thousandths (§5.1)."""

    difficulty = forms.CharField(label="D")
    execution = forms.CharField(label="E")
    neutral = forms.CharField(label="Neutrale Abzüge", initial="0")

    class Meta:
        model = Routine
        fields = ["gymnast", "apparatus", "difficulty", "execution", "neutral"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["gymnast"].queryset = Gymnast.objects.select_related("team").filter(
            team__competition__in=Competition.objects.not_archived()
        )
        if self.instance.pk and not self.instance._state.adding:
            for name in ("difficulty", "execution", "neutral"):
                self.initial[name] = rules.format_score(getattr(self.instance, name), rules.SCORE_DECIMALS)

    def _parse(self, name: str, score_field: ScoreField) -> int:
        try:
            return rules.parse_score(self.cleaned_data[name], score_field)
        except RuleViolation as error:
            raise forms.ValidationError(str(error)) from None

    def clean_difficulty(self):
        return self._parse("difficulty", ScoreField.DIFFICULTY)

    def clean_execution(self):
        return self._parse("execution", ScoreField.EXECUTION)

    def clean_neutral(self):
        return self._parse("neutral", ScoreField.NEUTRAL)


@admin.register(Routine)
class RoutineAdmin(admin.ModelAdmin):
    """Organizers may add, edit and delete routines at any time (§2.3), not in archives."""

    form = RoutineForm
    list_display = ["gymnast", "team", "apparatus", "rotation", "d", "e", "nd", "total_display"]
    list_filter = ["gymnast__team__competition", "apparatus", "gymnast__team"]
    search_fields = ["gymnast__name", "gymnast__team__name"]
    list_select_related = ["gymnast__team"]

    @admin.display(description="Mannschaft")
    def team(self, obj):
        return obj.gymnast.team

    @admin.display(description="Durchgang")
    def rotation(self, obj):
        return obj.rotation

    @admin.display(description="D")
    def d(self, obj):
        return rules.format_score(obj.difficulty)

    @admin.display(description="E")
    def e(self, obj):
        return rules.format_score(obj.execution)

    @admin.display(description="ND")
    def nd(self, obj):
        return rules.format_score(obj.neutral)

    @admin.display(description="Gesamt")
    def total_display(self, obj):
        return rules.format_score(obj.total)

    def has_change_permission(self, request, obj=None):
        return _editable(obj and obj.gymnast.team.competition) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _editable(obj and obj.gymnast.team.competition) and super().has_delete_permission(request, obj)
