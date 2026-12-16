"""Admin screens for organizers: competition setup (§2.3).

Setup data (teams and groups) is editable only during setup; the system creates
and assigns the judges panels (§2.2), and organizers enter their judges and print
their logins; team members stay editable while the competition runs;
archived competitions are read-only (§1, §7.1). The rules themselves are
checked in the models' clean() methods and in rules.py.
"""

from __future__ import annotations

from django import forms
from django.contrib import admin, messages
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from competition import rules, services
from competition.models import (
    Competition,
    Gymnast,
    Judge,
    JudgesPanel,
    Routine,
    Team,
)
from competition.rules import RuleViolation, ScoreField



def _editable(competition: Competition | None) -> bool:
    return competition is None or not competition.is_archived


def _in_setup(competition: Competition | None) -> bool:
    return competition is None or competition.is_setup


class CurrentCompetitionMixin:
    """Offer only the competition that is not archived when creating objects, preselected."""

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "competition":
            kwargs["queryset"] = Competition.objects.not_archived()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        current = Competition.objects.current()
        if current is not None:
            initial.setdefault("competition", current.pk)
        return initial


class CompetitionFilter(admin.SimpleListFilter):
    """Filter lists by competition. Always shown; without a choice, the current competition."""

    title = "Wettkampf"
    parameter_name = "competition"
    field_path = "competition"  # set per list, see competition_filter()
    ALL = "all"

    def lookups(self, request, model_admin):
        return [(str(competition.pk), str(competition)) for competition in Competition.objects.all()]

    def has_output(self):
        return True

    def value(self):
        value = super().value()
        if value is None:
            current = Competition.objects.current()
            return str(current.pk) if current else self.ALL
        return value

    def queryset(self, request, queryset):
        value = self.value()
        if value == self.ALL or not value.isdigit():
            return queryset
        return queryset.filter(**{self.field_path: value})

    def choices(self, changelist):
        yield {
            "selected": self.value() == self.ALL,
            "query_string": changelist.get_query_string({self.parameter_name: self.ALL}),
            "display": "Alle",
        }
        for lookup, title in self.lookup_choices:
            yield {
                "selected": self.value() == lookup,
                "query_string": changelist.get_query_string({self.parameter_name: lookup}),
                "display": title,
            }


def competition_filter(field_path: str) -> type[CompetitionFilter]:
    return type("CompetitionFilter", (CompetitionFilter,), {"field_path": field_path})


def _changelist_url(model, competition: Competition) -> str:
    url = reverse(f"admin:competition_{model._meta.model_name}_changelist")
    return f"{url}?{CompetitionFilter.parameter_name}={competition.pk}"


# --- Competition --------------------------------------------------------------


class TeamInlineForm(forms.ModelForm):
    def clean(self):
        cleaned_data = super().clean()
        group = cleaned_data.get("group")
        # The competition as edited on the same page, not as stored.
        competition = cleaned_data.get("competition") or self.instance.competition
        if group is not None and group > competition.num_groups:
            # The number of groups is being lowered: the team is redistributed (see save_related).
            cleaned_data["group"] = None
        return cleaned_data


class TeamInline(admin.TabularInline):
    model = Team
    form = TeamInlineForm
    fields = ["name", "group", "num_gymnasts"]
    readonly_fields = ["num_gymnasts"]
    extra = 0
    show_change_link = True  # the team page holds its team members, editable while running (§4.1)

    @admin.display(description="Turner/innen")
    def num_gymnasts(self, obj):
        return obj.gymnasts.count() if obj.pk else ""

    def get_readonly_fields(self, request, obj=None):
        if not _in_setup(obj):
            return ["name", "group", "num_gymnasts"]
        return super().get_readonly_fields(request, obj)

    def has_add_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return _editable(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_delete_permission(request, obj)


class JudgesPanelInline(admin.TabularInline):
    """The competition's judges panels, created by the system (§2.2); "Ändern" opens a panel
    to enter its judges."""

    model = JudgesPanel
    verbose_name_plural = "Kampfgerichte"
    fields = ["label", "judge_names", "login", "route"]
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("competition", "user").prefetch_related("judges")

    @admin.display(description="Kampfgericht")
    def label(self, obj):
        return obj.label

    @admin.display(description="Kampfrichter/innen")
    def judge_names(self, obj):
        names = ", ".join(judge.name for judge in obj.judges.all())
        return names or format_html('<span class="errornote" style="padding:2px 6px">{}</span>', "noch keine")

    @admin.display(description="Benutzername")
    def login(self, obj):
        return obj.user.username

    @admin.display(description="Weg (Durchgang 1–4)")
    def route(self, obj):
        return ", ".join(a.label if a else "frei" for a in obj.route().values())

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return _editable(obj) and super().has_change_permission(request, obj)


def credentials_response(modeladmin, request, queryset, panels, action: str):
    """Ask for confirmation, then generate new passwords and show the print sheet (§2.2)."""
    if request.POST.get("confirm") != "yes":
        return TemplateResponse(
            request,
            "admin/competition/credentials_confirm.html",
            {
                **modeladmin.admin_site.each_context(request),
                "title": "Zugangsdaten neu erzeugen",
                "queryset": queryset,
                "panels": panels,
                "action": action,
                "opts": modeladmin.model._meta,
            },
        )
    try:
        credentials = services.new_passwords(panels)
    except RuleViolation as error:
        modeladmin.message_user(request, str(error), messages.ERROR)
        return None
    response = TemplateResponse(
        request,
        "admin/competition/credentials.html",
        {"credentials": credentials, "login_url": request.build_absolute_uri("/")},
    )
    response["Cache-Control"] = "no-store"
    return response


@admin.register(Competition)
class CompetitionAdmin(admin.ModelAdmin):
    list_display = ["name", "date", "num_groups", "state"]
    list_filter = ["state"]
    readonly_fields = ["state", "progress", "readiness"]
    inlines = [TeamInline, JudgesPanelInline]
    actions = ["distribute_teams", "print_credentials"]

    def get_fieldsets(self, request, obj=None):
        main = ("name", "date", "num_groups")
        if obj is None:
            return [(None, {"fields": main})]
        return [
            (None, {"fields": main}),
            ("Stand", {"fields": ["state", "progress", "readiness"]}),
        ]

    def get_inline_instances(self, request, obj=None):
        # Judges panels appear once the system has created them with the competition.
        return [
            inline
            for inline in super().get_inline_instances(request, obj)
            if obj is not None or not isinstance(inline, JudgesPanelInline)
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

    def change_view(self, request, object_id, form_url="", extra_context=None):
        competition = self.get_object(request, object_id)
        if competition is not None:
            extra_context = {**(extra_context or {}), "competition_links": self._links(competition)}
        return super().change_view(request, object_id, form_url, extra_context)

    def _links(self, competition: Competition) -> list[tuple[str, str]]:
        """Shortcuts to this competition's teams, judges panels and, once started, routines."""
        links = [
            (f"Mannschaften ({competition.teams.count()})", _changelist_url(Team, competition)),
            (f"Kampfgerichte ({competition.judges_panels.count()})", _changelist_url(JudgesPanel, competition)),
        ]
        if not competition.is_setup:
            routines = Routine.objects.filter(gymnast__team__competition=competition).count()
            links.append((f"Übungen ({routines})", _changelist_url(Routine, competition)))
        return links

    def save_related(self, request, form, formsets, change):
        # After the team rows are saved, so that they cannot overwrite the new distribution.
        super().save_related(request, form, formsets, change)
        competition = form.instance
        if not change:
            services.sync_judges_panels(competition)
        elif "num_groups" in form.changed_data:
            services.distribute_teams(competition)
            services.sync_judges_panels(competition)
            self.message_user(
                request, "Mannschaften und Kampfgerichte wurden an die neue Anzahl der Riegen angepasst."
            )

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

    @admin.action(description="Mannschaften automatisch auf Riegen verteilen")
    def distribute_teams(self, request, queryset):
        for competition in queryset:
            try:
                services.distribute_teams(competition)
            except RuleViolation as error:
                self.message_user(request, f"{competition}: {error}", messages.ERROR)
            else:
                self.message_user(request, f"{competition}: Mannschaften wurden verteilt.")

    @admin.action(description="Zugangsdaten der Kampfgerichte drucken (erzeugt neue Passwörter)")
    def print_credentials(self, request, queryset):
        panels = list(JudgesPanel.objects.filter(competition__in=queryset).select_related("competition", "user"))
        return credentials_response(self, request, queryset, panels, "print_credentials")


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
    list_filter = [competition_filter("competition"), "group"]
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


class JudgeInline(admin.TabularInline):
    model = Judge
    fields = ["name"]
    extra = 0
    min_num = 1

    def get_formset(self, request, obj=None, **kwargs):
        kwargs["validate_min"] = True  # at least one judge per panel (§2.2)
        return super().get_formset(request, obj, **kwargs)

    def has_add_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_delete_permission(request, obj)


@admin.register(JudgesPanel)
class JudgesPanelAdmin(admin.ModelAdmin):
    """The system creates and deletes judges panels (§2.2); organizers enter the judges."""

    list_display = ["label", "competition", "judge_names", "login"]
    list_filter = [competition_filter("competition"), "gender"]
    list_select_related = ["competition", "user"]
    fields = ["competition", "label", "login", "route"]
    readonly_fields = fields
    inlines = [JudgeInline]
    actions = ["print_credentials"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("judges")

    @admin.display(description="Kampfgericht")
    def label(self, obj):
        return obj.label

    @admin.display(description="Kampfrichter/innen")
    def judge_names(self, obj):
        return ", ".join(judge.name for judge in obj.judges.all())

    @admin.display(description="Benutzername")
    def login(self, obj):
        return obj.user.username

    @admin.display(description="Weg")
    def route(self, obj):
        return format_html_join(
            "", "<div>Durchgang {}: {}</div>",
            ((rotation, a.label if a else "frei") for rotation, a in obj.route().items()),
        )

    @admin.action(description="Neue Passwörter erzeugen und drucken")
    def print_credentials(self, request, queryset):
        panels = list(queryset.select_related("competition", "user"))
        return credentials_response(self, request, queryset, panels, "print_credentials")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_change_permission(request, obj)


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
    list_filter = [competition_filter("gymnast__team__competition"), "apparatus", "gymnast__team"]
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
