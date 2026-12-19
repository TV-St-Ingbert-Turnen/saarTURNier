"""Admin screens for organizers: competition setup (§2.3).

Setup data (teams and groups) is editable only during setup; the system creates
and assigns the judges panels (§2.2), and organizers enter their judges and print
their logins; team members stay editable while the competition runs;
archived competitions are read-only (§1, §7.1). The rules themselves are
checked in the models' clean() methods and in rules.py.
"""

from __future__ import annotations

import json

import segno
from django import forms
from django.contrib import admin, messages
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db.models import Case, When
from django.http import Http404, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from competition import judge_views, rules, services
from competition.models import (
    Competition,
    Gymnast,
    Judge,
    JudgesPanel,
    Routine,
    Team,
)
from competition.rules import Apparatus, CompetitionState, Gender, RuleViolation, ScoreField



class NoSaveAndAddAnother:
    """Hide "Sichern und neu hinzufügen": there is one competition at a time, and teams and
    judges panels are created on the competition page."""

    def render_change_form(self, request, context, *args, **kwargs):
        context["show_save_and_add_another"] = False
        return super().render_change_form(request, context, *args, **kwargs)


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


def _is_running(competition: Competition | None) -> bool:
    return competition is not None and competition.state == CompetitionState.RUNNING


def _add_routine_link(query: str):
    return format_html('<a href="{}?{}">Übung erfassen</a>', reverse("admin:competition_routine_add"), query)


def _setup_exists() -> bool:
    return Competition.objects.filter(state=CompetitionState.SETUP).exists()


def _without_bulk_delete(actions: dict, allowed: bool) -> dict:
    """Offer "delete selected" only where deleting can succeed."""
    if not allowed:
        actions.pop("delete_selected", None)
    return actions


def _changelist_url(model, competition: Competition) -> str:
    url = reverse(f"admin:competition_{model._meta.model_name}_changelist")
    return f"{url}?{CompetitionFilter.parameter_name}={competition.pk}"


# --- Competition --------------------------------------------------------------


class LinkedNameInput(forms.TextInput):
    """A team's name shown as a link to its page; the pencil next to it reveals the field."""

    template_name = "admin/competition/widgets/linked_name.html"

    def __init__(self, url: str, attrs=None):
        super().__init__({**(attrs or {}), "hidden": True})
        self.url = url

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"]["url"] = self.url
        return context


class TeamInlineForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and "name" in self.fields:
            url = reverse("admin:competition_team_change", args=[self.instance.pk])
            self.fields["name"].widget = LinkedNameInput(url, self.fields["name"].widget.attrs)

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
    fields = ["name", "group", "num_gymnasts", "add_routine"]
    readonly_fields = ["num_gymnasts", "add_routine"]
    classes = ["no-row-titles"]  # the team name links to the team page instead (§4.1)
    extra = 0

    class Media:
        js = ["competition/admin_inlines.js"]

    def get_fields(self, request, obj=None):
        if not _in_setup(obj):
            return ["team_link", "group", "num_gymnasts", "add_routine"]
        return self.fields

    @admin.display(description="Name")
    def team_link(self, obj):
        # The team page holds the team members, editable while running (§4.1).
        return format_html('<a href="{}">{}</a>', reverse("admin:competition_team_change", args=[obj.pk]), obj.name)

    @admin.display(description="Turner/innen")
    def num_gymnasts(self, obj):
        return obj.gymnasts.count() if obj.pk else ""

    @admin.display(description="")
    def add_routine(self, obj):
        if obj.pk and _is_running(obj.competition):
            return _add_routine_link(f"team={obj.pk}")
        return ""

    def get_readonly_fields(self, request, obj=None):
        if not _in_setup(obj):
            return ["team_link", "group", "num_gymnasts", "add_routine"]
        return super().get_readonly_fields(request, obj)

    def has_add_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return _editable(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _in_setup(obj) and super().has_delete_permission(request, obj)


class NamesWidget(forms.Widget):
    """One text field per name, and a button that adds another (admin_inlines.js)."""

    template_name = "admin/competition/widgets/names.html"

    def format_value(self, value):
        return list(value or []) or [""]

    def value_from_datadict(self, data, files, name):
        return data.getlist(name) if hasattr(data, "getlist") else data.get(name, [])

    def value_omitted_from_data(self, data, files, name):
        return name not in data


class NamesField(forms.Field):
    widget = NamesWidget

    def to_python(self, value):
        if isinstance(value, str):
            value = [value]
        return [name.strip() for name in value or [] if name and name.strip()]

    def has_changed(self, initial, data):
        return self.to_python(initial) != self.to_python(data)


class JudgesPanelInlineForm(forms.ModelForm):
    """The judges of a panel, one field per name, so that all panels are filled in on one page."""

    judges = NamesField(label="Kampfrichter/innen", required=False)

    class Meta:
        model = JudgesPanel
        fields = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["judges"].initial = [judge.name for judge in self.instance.judges.all()]

    def clean_judges(self):
        names = self.cleaned_data["judges"]
        if not names and not self.instance.competition.is_setup:
            # Before the start, the start check reports it; afterwards a panel keeps its judges (§2.2).
            raise forms.ValidationError("Mindestens eine Kampfrichterin oder ein Kampfrichter.")
        return names

    def save(self, commit=True):
        panel = super().save(commit)
        if "judges" in self.changed_data:
            names = self.cleaned_data["judges"]
            current = list(panel.judges.all())
            for judge, name in zip(current, names):
                if judge.name != name:
                    judge.name = name
                    judge.save(update_fields=["name"])
            for judge in current[len(names):]:
                judge.delete()
            Judge.objects.bulk_create(Judge(panel=panel, name=name) for name in names[len(current):])
        return panel


class JudgesPanelInline(admin.TabularInline):
    """The competition's judges panels, created by the system (§2.2), with their judges
    editable in place."""

    model = JudgesPanel
    form = JudgesPanelInlineForm
    verbose_name_plural = "Kampfgerichte"
    template = "admin/competition/judgespanel_inline.html"  # adds the print link below the table
    fields = ["label", "judges", "login", "route"]
    readonly_fields = ["label", "login", "route"]
    classes = ["no-row-titles"]  # the "Kampfgericht" column names the panel already
    extra = 0
    can_delete = False

    class Media:
        js = ["competition/admin_inlines.js"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("competition", "user").prefetch_related("judges")

    @admin.display(description="Kampfgericht")
    def label(self, obj):
        return obj.label

    def get_fields(self, request, obj=None):
        if self.has_change_permission(request, obj):
            return self.fields
        return ["label", "judge_names", "login", "route"]  # archived: read-only names

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields if self.has_change_permission(request, obj) else self.get_fields(request, obj)

    @admin.display(description="Kampfrichter/innen")
    def judge_names(self, obj):
        return ", ".join(judge.name for judge in obj.judges.all())

    @admin.display(description="Benutzername")
    def login(self, obj):
        return format_html('<span class="login-name">{}</span>', obj.user.username)

    @admin.display(description="Weg (Durchgang 1–4)")
    def route(self, obj):
        return format_html_join(
            "", '<span class="route-step"><b>{}</b> {}</span>',
            ((rotation, _compact_label(a)) for rotation, a in obj.route().items()),
        )

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return _editable(obj) and super().has_change_permission(request, obj)


def _compact_label(apparatus: Apparatus | None) -> str:
    """ "Boden (w)" for "Boden (weiblich)": the route of a panel fits on one line."""
    if apparatus is None:
        return "frei"
    return apparatus.label.replace("(weiblich)", "(w)").replace("(männlich)", "(m)")


def credentials_response(modeladmin, request, queryset, panels, action: str, cancel_url: str = ""):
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
                # New passwords during the competition log the tablets out in the middle of a rotation.
                "running": any(not panel.competition.is_setup for panel in panels),
                "action": action,
                "cancel_url": cancel_url,
                "opts": modeladmin.model._meta,
            },
        )
    try:
        credentials = services.new_passwords(panels)
    except RuleViolation as error:
        modeladmin.message_user(request, str(error), messages.ERROR)
        return None
    slips = []
    for panel, password in credentials:
        link = request.build_absolute_uri(reverse("competition:judge_qr", args=[judge_views.qr_token(panel.user)]))
        qr = segno.make(link, error="m").svg_inline(scale=3, title=f"Anmeldung {panel.label}")
        slips.append((panel, password, mark_safe(qr)))  # segno's own SVG; the link holds no markup
    response = TemplateResponse(
        request,
        "admin/competition/credentials.html",
        {"credentials": credentials, "slips": slips, "login_url": request.build_absolute_uri(reverse("competition:judge_login"))},
    )
    response["Cache-Control"] = "no-store"
    return response


@admin.register(Competition)
class CompetitionAdmin(NoSaveAndAddAnother, admin.ModelAdmin):
    list_display = ["name", "date", "num_groups", "state"]
    list_filter = ["state"]
    readonly_fields = ["state", "progress", "readiness"]
    inlines = [TeamInline, JudgesPanelInline]
    actions = ["distribute_teams", "print_credentials"]

    def get_urls(self):
        view = self.admin_site.admin_view(self.credentials_view)
        return [
            path("<path:object_id>/zugangsdaten/", view, name="competition_competition_credentials"),
            *super().get_urls(),
        ]

    def credentials_view(self, request, object_id):
        """Print the logins of one competition's judges panels, linked below its panel list."""
        competition = self.get_object(request, object_id)
        if competition is None:
            raise Http404
        if not self.has_change_permission(request, competition):
            raise PermissionDenied
        change_url = reverse("admin:competition_competition_change", args=[competition.pk])
        panels = list(competition.judges_panels.select_related("competition", "user"))
        queryset = Competition.objects.filter(pk=competition.pk)
        response = credentials_response(self, request, queryset, panels, "", cancel_url=change_url)
        return response or HttpResponseRedirect(change_url)

    def get_fieldsets(self, request, obj=None):
        main = ("name", "date", "num_groups")
        if obj is None:
            return [(None, {"fields": main})]
        state = ["state", "progress", "readiness"] if obj.is_setup else ["state", "progress"]
        return [(None, {"fields": main}), ("Stand", {"fields": state})]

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

    def has_add_permission(self, request):
        # At most one competition is not archived (§1).
        return not Competition.objects.not_archived().exists() and super().has_add_permission(request)

    def get_actions(self, request, action_location=admin.ActionLocation.CHANGE_LIST):
        actions = super().get_actions(request, action_location=action_location)
        return _without_bulk_delete(actions, _setup_exists())

    def delete_queryset(self, request, queryset):
        if queryset.exclude(state=CompetitionState.SETUP).exists():
            raise PermissionDenied
        super().delete_queryset(request, queryset)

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
        badges = format_html_join(
            "", '<span class="rotation-badge rotation-{}">Durchgang {}: {}</span>',
            (
                (state.lower(), rotation, labels[state])
                for rotation in range(1, rules.NUM_ROTATIONS + 1)
                for state in [str(status.rotation_state(rotation))]
            ),
        )
        link = format_html('<a href="{}">Zur Wettkampfsteuerung</a>', reverse("competition:control"))
        return format_html('<div class="rotation-badges">{}</div><p class="control-link">{}</p>', badges, link)

    @admin.display(description="Startbereit")
    def readiness(self, obj):
        if not obj.is_setup:
            return "Der Wettkampf wurde gestartet."
        items = services.setup_checklist(obj)
        blocking = [item for item in items if item.blocking]
        hints = [item for item in items if not item.blocking]
        parts = [format_html("<p>{}</p>", "Noch nicht: " if blocking else "Ja, der Wettkampf kann starten.")]
        for title, group in (("", blocking), ("Hinweise", hints)):
            if not group:
                continue
            if title:
                parts.append(format_html("<p>{}:</p>", title))
            parts.append(format_html(
                '<ul class="checklist">{}</ul>',
                format_html_join("", '<li><a href="{}">{}</a></li>', ((item.url, item.text) for item in group)),
            ))
        return mark_safe("".join(parts))  # every part was built and escaped by format_html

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


class GymnastInlineForm(forms.ModelForm):
    """A team member row; "Mannschaft" moves the gymnast to another team (§4.1)."""

    move_to = forms.ModelChoiceField(queryset=Team.objects.none(), required=False, label="Mannschaft")
    teams = Team.objects.none()  # the competition's teams, set by GymnastInline.get_formset
    parent_team: Team | None = None  # the team whose page this is, set by GymnastInline.get_formset

    class Meta:
        model = Gymnast
        fields = ["name", "gender"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["move_to"].queryset = self.teams
        if self.instance.pk:
            self.fields["move_to"].empty_label = None
            self.fields["move_to"].initial = self.instance.team_id
        else:
            # New team members join the team they are added to; show that team, not the first one.
            self.fields["move_to"].empty_label = "–"
            self.fields["move_to"].initial = self.parent_team.pk if self.parent_team else None
            self.fields["move_to"].disabled = True
            self.fields["move_to"].required = False

    def clean(self):
        cleaned_data = super().clean()
        move_to = cleaned_data.get("move_to")
        if self.instance.pk and move_to is not None:
            # Replaces the parent team, so that the model validates and saves the move.
            cleaned_data["team"] = move_to
        return cleaned_data


class GymnastInline(admin.TabularInline):
    model = Gymnast
    form = GymnastInlineForm
    fields = ["name", "gender", "move_to", "add_routine"]
    readonly_fields = ["add_routine"]
    classes = ["no-row-titles", "gender-sections"]  # admin_inlines.js adds the women/men header rows

    class Media:
        js = ["competition/admin_inlines.js"]

    def get_extra(self, request, obj=None, **kwargs):
        # Several empty rows while teams are being entered; unused rows are ignored.
        return 5 if obj is not None and obj.competition.is_setup else 1

    def get_queryset(self, request):
        # Women first, then men, as in the results (§9.2)
        women_first = Case(When(gender=Gender.WOMEN.value, then=0), default=1)
        return super().get_queryset(request).order_by(women_first, "name")

    def get_formset(self, request, obj=None, **kwargs):
        teams = Team.objects.filter(competition=obj.competition) if obj else Team.objects.none()
        kwargs["form"] = type("GymnastInlineForm", (GymnastInlineForm,), {"teams": teams, "parent_team": obj})
        return super().get_formset(request, obj, **kwargs)

    @admin.display(description="")
    def add_routine(self, obj):
        if obj.pk and _is_running(obj.team.competition):
            return _add_routine_link(f"gymnast={obj.pk}")
        return ""

    def has_add_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _editable(obj and obj.competition) and super().has_delete_permission(request, obj)


@admin.register(Team)
class TeamAdmin(NoSaveAndAddAnother, CurrentCompetitionMixin, admin.ModelAdmin):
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

    def has_add_permission(self, request):
        # Teams belong to the competition in setup; afterwards they are fixed (§4.1).
        return _setup_exists() and super().has_add_permission(request)

    def get_actions(self, request, action_location=admin.ActionLocation.CHANGE_LIST):
        actions = super().get_actions(request, action_location=action_location)
        return _without_bulk_delete(actions, _setup_exists())

    def delete_queryset(self, request, queryset):
        if queryset.exclude(competition__state=CompetitionState.SETUP).exists():
            raise PermissionDenied
        super().delete_queryset(request, queryset)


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
class JudgesPanelAdmin(NoSaveAndAddAnother, admin.ModelAdmin):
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


class RoutineTeamFilter(admin.SimpleListFilter):
    """Teams of the competition chosen in the competition filter (default: the current one)."""

    title = "Mannschaft"
    parameter_name = "team"

    def lookups(self, request, model_admin):
        chosen = request.GET.get(CompetitionFilter.parameter_name)
        teams = Team.objects.select_related("competition").order_by("name")
        if chosen is None:
            current = Competition.objects.current()
            chosen = str(current.pk) if current else CompetitionFilter.ALL
        if chosen.isdigit():
            return [(str(team.pk), team.name) for team in teams.filter(competition_id=chosen)]
        return [(str(team.pk), f"{team.name} ({team.competition})") for team in teams]

    def queryset(self, request, queryset):
        value = self.value()
        return queryset.filter(gymnast__team_id=value) if value and value.isdigit() else queryset


class ReadOnlyText(forms.Widget):
    """A value shown as text, not as a field; routine_form.js can still update it (an <output>)."""

    def render(self, name, value, attrs=None, renderer=None):
        return format_html(
            '<output name="{}" id="{}" class="readonly-value">{}</output>',
            name, (attrs or {}).get("id", f"id_{name}"), value or "",
        )


class RoutineForm(forms.ModelForm):
    """Scores are typed as points ("8,75") and stored in thousandths (§5.1).

    Only gymnasts of the running competition can be chosen, grouped by team. The
    admin preselects a team or gymnast from the link that opened the form
    (?team= or ?gymnast=). The total is calculated live in the browser and
    recalculated on the server (§5.2).
    """

    competition_info = forms.CharField(label="Wettkampf", required=False, disabled=True, widget=ReadOnlyText)
    team_info = forms.CharField(label="Mannschaft", required=False, disabled=True, widget=ReadOnlyText)
    # An empty field counts as 0, but at least one must be filled in (§5.1, rules.parse_routine_scores).
    difficulty = forms.CharField(label="D", required=False)
    execution = forms.CharField(label="E", required=False)
    neutral = forms.CharField(label="Neutrale Abzüge", required=False)
    total = forms.CharField(
        label="Gesamt", required=False, disabled=True, widget=ReadOnlyText,
        help_text="D + E − neutrale Abzüge, mindestens 0",
    )

    preset_team: str | None = None  # set by RoutineAdmin.get_form from the request

    class Meta:
        model = Routine
        fields = [
            "competition_info", "team_info", "gymnast", "apparatus",
            "difficulty", "execution", "neutral", "total",
        ]

    class Media:
        js = ["competition/scores.js", "competition/routine_form.js"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        editing = self.instance.pk is not None and not self.instance._state.adding
        competition = (
            self.instance.gymnast.team.competition
            if editing
            else Competition.objects.filter(state=CompetitionState.RUNNING).first()
        )
        gymnasts = Gymnast.objects.select_related("team").filter(team__competition=competition)
        preset = self._preset_gymnast()
        team_id = preset.team_id if preset else self.preset_team
        if team_id and not editing:
            gymnasts = gymnasts.filter(team_id=team_id)
        gymnasts = gymnasts.order_by("team__name", "name")

        field = self.fields["gymnast"]
        field.queryset = gymnasts
        groups: dict[str, list[tuple[int, str]]] = {}
        for gymnast in gymnasts:
            groups.setdefault(gymnast.team.name, []).append((gymnast.pk, gymnast.name))
        field.choices = [("", "---------"), *groups.items()]
        # The admin wraps the select (RelatedFieldWidgetWrapper); the data belongs on the select itself.
        select = getattr(field.widget, "widget", field.widget)
        select.attrs["data-genders"] = json.dumps({str(g.pk): g.gender for g in gymnasts})
        # The routine limit per team and apparatus (§4.2), shown next to the apparatus before saving.
        select.attrs["data-teams"] = json.dumps({str(g.pk): [g.team_id, g.team.name] for g in gymnasts})
        counts: dict[str, int] = {}
        for team_id, apparatus in Routine.objects.filter(gymnast__in=gymnasts).values_list("gymnast__team_id", "apparatus"):
            counts[f"{team_id}:{apparatus}"] = counts.get(f"{team_id}:{apparatus}", 0) + 1
        self.fields["apparatus"].widget.attrs["data-counts"] = json.dumps(counts)
        self.fields["apparatus"].widget.attrs["data-max"] = str(rules.MAX_ROUTINES_PER_TEAM_APPARATUS)
        if editing:
            self.fields["apparatus"].widget.attrs["data-own"] = f"{self.instance.gymnast.team_id}:{self.instance.apparatus}"
        self.fields["apparatus"].widget.attrs["data-genders"] = json.dumps(
            {apparatus.value: apparatus.gender.value for apparatus in Apparatus}
        )

        self.initial["competition_info"] = str(competition) if competition else ""
        if editing:
            self.initial["team_info"] = self.instance.gymnast.team.name
            for name in ("difficulty", "execution", "neutral"):
                self.initial[name] = rules.format_score(getattr(self.instance, name), rules.SCORE_DECIMALS)
            self.initial["total"] = rules.format_score(self.instance.total, rules.SCORE_DECIMALS)
        elif team_id:
            team = Team.objects.filter(pk=team_id).first()
            self.initial["team_info"] = team.name if team else ""

    def _preset_gymnast(self) -> Gymnast | None:
        gymnast_id = self.initial.get("gymnast")
        if gymnast_id and str(gymnast_id).isdigit():
            return Gymnast.objects.filter(pk=gymnast_id).first()
        return None

    def _parse(self, name: str, score_field: ScoreField) -> str:
        text = self.cleaned_data[name].strip()
        if text:
            try:
                rules.parse_score(text, score_field)
            except RuleViolation as error:
                raise forms.ValidationError(str(error)) from None
        return text

    def clean_difficulty(self):
        return self._parse("difficulty", ScoreField.DIFFICULTY)

    def clean_execution(self):
        return self._parse("execution", ScoreField.EXECUTION)

    def clean_neutral(self):
        return self._parse("neutral", ScoreField.NEUTRAL)

    def clean(self):
        cleaned = super().clean()
        names = ("difficulty", "execution", "neutral")
        if all(name in cleaned for name in names):  # each one valid on its own
            try:
                scores = rules.parse_routine_scores(*(cleaned[name] for name in names))
            except RuleViolation as error:
                raise forms.ValidationError(str(error)) from None
            cleaned.update(zip(names, scores))
        return cleaned


@admin.register(Routine)
class RoutineAdmin(admin.ModelAdmin):
    """Organizers add, edit and delete routines while the competition is running (§2.3)."""

    form = RoutineForm
    list_display = ["gymnast", "team", "apparatus", "rotation", "d", "e", "nd", "total_display"]
    list_filter = [competition_filter("gymnast__team__competition"), "apparatus", RoutineTeamFilter]
    search_fields = ["gymnast__name", "gymnast__team__name"]
    list_select_related = ["gymnast__team"]

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change, **kwargs)
        team = request.GET.get("team")
        return type(form.__name__, (form,), {"preset_team": team if team and team.isdigit() else None})

    def response_add(self, request, obj, post_url_continue=None):
        # Opened from a team or team member: go back to the team after saving.
        if ("team" in request.GET or "gymnast" in request.GET) and not (
            "_addanother" in request.POST or "_continue" in request.POST
        ):
            self.message_user(request, f"Übung „{obj}“ wurde gespeichert.", messages.SUCCESS)
            return HttpResponseRedirect(reverse("admin:competition_team_change", args=[obj.gymnast.team_id]))
        return super().response_add(request, obj, post_url_continue)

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

    def has_add_permission(self, request):
        running = Competition.objects.filter(state=CompetitionState.RUNNING).exists()
        return running and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        allowed = obj is None or _is_running(obj.gymnast.team.competition)
        return allowed and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        allowed = obj is None or _is_running(obj.gymnast.team.competition)
        return allowed and super().has_delete_permission(request, obj)


# --- Accounts -------------------------------------------------------------------

# Permission groups are not used: organizers are superusers, and judges panel logins are
# recognized by their panel. Hidden from the admin until organizer rights need them.
if admin.site.is_registered(Group):
    admin.site.unregister(Group)
