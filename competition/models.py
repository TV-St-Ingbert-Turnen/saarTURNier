"""Database models of a competition.

Models store data and check the rules from `rules.py` in `clean()`, so that the
admin and every other form enforce them. Actions that change state or need a
lock (starting, ending a rotation, saving a judge's score) live in
`services.py`. Section references (§) point to docs/spec.md.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q, Value

from competition import rules
from competition.rules import (
    APPARATUS_PAIRS,
    Apparatus,
    CompetitionState,
    CompetitionStatus,
    Gender,
    RuleViolation,
)

GENDER_CHOICES = [(Gender.WOMEN, "weiblich"), (Gender.MEN, "männlich")]
APPARATUS_CHOICES = [(apparatus.value, apparatus.label) for apparatus in Apparatus]
APPARATUS_PAIR_CHOICES = [(number, pair.label) for number, pair in APPARATUS_PAIRS.items()]
STATE_CHOICES = [
    (CompetitionState.SETUP, "Vorbereitung"),
    (CompetitionState.RUNNING, "Läuft"),
    (CompetitionState.ARCHIVED, "Archiviert"),
]
GROUP_CHOICES = [(group, f"Riege {group}") for group in range(rules.MIN_GROUPS, rules.MAX_GROUPS + 1)]


class CompetitionQuerySet(models.QuerySet):
    def not_archived(self):
        return self.exclude(state=CompetitionState.ARCHIVED)

    def current(self) -> Competition | None:
        """The competition that is not archived, if there is one (§1)."""
        return self.not_archived().first()


class Competition(models.Model):
    """One competition, e.g. one per year (§1). At most one is not archived."""

    name = models.CharField("Name", max_length=200)
    date = models.DateField("Datum")
    num_groups = models.PositiveSmallIntegerField("Anzahl Riegen", choices=GROUP_CHOICES, default=4)

    # The stored part of the state; everything else is derived (rules.CompetitionStatus).
    state = models.CharField(
        "Status", max_length=10, choices=STATE_CHOICES, default=CompetitionState.SETUP, editable=False
    )
    ended_rotations = models.PositiveSmallIntegerField("Beendete Durchgänge", default=0, editable=False)
    completed_apparatus = models.JSONField(
        "Abgeschlossene Geräte im aktiven Durchgang", default=list, blank=True, editable=False
    )

    objects = CompetitionQuerySet.as_manager()

    class Meta:
        verbose_name = "Wettkampf"
        verbose_name_plural = "Wettkämpfe"
        ordering = ["-date", "-id"]
        constraints = [
            models.UniqueConstraint(
                Value(1),
                condition=~Q(state=CompetitionState.ARCHIVED),
                name="one_competition_not_archived",
                violation_error_message=(
                    "Ein neuer Wettkampf kann erst angelegt werden, wenn alle anderen archiviert sind."
                ),
            ),
            models.CheckConstraint(
                condition=Q(num_groups__gte=rules.MIN_GROUPS, num_groups__lte=rules.MAX_GROUPS),
                name="num_groups_in_range",
            ),
            models.CheckConstraint(
                condition=Q(ended_rotations__lte=rules.NUM_ROTATIONS), name="ended_rotations_in_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.date:%d.%m.%Y})"

    @property
    def status(self) -> CompetitionStatus:
        return CompetitionStatus(
            num_groups=self.num_groups,
            state=CompetitionState(self.state),
            ended_rotations=self.ended_rotations,
            completed_apparatus=frozenset(Apparatus(a) for a in self.completed_apparatus),
        )

    def set_status(self, status: CompetitionStatus) -> None:
        """Copy a new status from a rules transition onto the model (not saved)."""
        self.state = status.state
        self.ended_rotations = status.ended_rotations
        self.completed_apparatus = sorted(status.completed_apparatus)

    @property
    def is_setup(self) -> bool:
        return self.state == CompetitionState.SETUP

    @property
    def is_archived(self) -> bool:
        return self.state == CompetitionState.ARCHIVED

    def clean(self) -> None:
        if self.pk is None:
            if Competition.objects.not_archived().exists():
                raise ValidationError(
                    "Ein neuer Wettkampf kann erst angelegt werden, wenn alle anderen archiviert sind."
                )
            return
        stored = Competition.objects.filter(pk=self.pk).values("num_groups", "state").first()
        if stored and stored["state"] != CompetitionState.SETUP and stored["num_groups"] != self.num_groups:
            raise ValidationError(
                {"num_groups": "Die Anzahl der Riegen kann nur in der Vorbereitung geändert werden."}
            )
        if stored and stored["state"] == CompetitionState.ARCHIVED:
            raise ValidationError("Archivierte Wettkämpfe können nicht geändert werden.")


def _require_setup(competition: Competition, what: str) -> None:
    """Teams, groups and panel assignments can only change during setup (§7.1)."""
    if not competition.is_setup:
        raise ValidationError(f"{what} können nur in der Vorbereitung geändert werden.")


def _require_not_archived(competition: Competition) -> None:
    if competition.is_archived:
        raise ValidationError("Archivierte Wettkämpfe können nicht geändert werden.")


class Team(models.Model):
    competition = models.ForeignKey(
        Competition, on_delete=models.CASCADE, related_name="teams", verbose_name="Wettkampf"
    )
    name = models.CharField("Name", max_length=200)
    group = models.PositiveSmallIntegerField(
        "Riege",
        choices=GROUP_CHOICES,
        null=True,
        blank=True,
        help_text="Leer lassen: die Mannschaft kommt automatisch in die kleinste Riege.",
    )

    class Meta:
        verbose_name = "Mannschaft"
        verbose_name_plural = "Mannschaften"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["competition", "name"], name="unique_team_name"),
        ]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        if self.competition_id is None:
            return
        if self.pk is None or self._setup_fields_changed():
            _require_setup(self.competition, "Mannschaften und Riegen")
        if self.group is not None and self.group > self.competition.num_groups:
            raise ValidationError(
                {"group": f"Der Wettkampf hat nur {self.competition.num_groups} Riegen."}
            )

    def _setup_fields_changed(self) -> bool:
        stored = Team.objects.filter(pk=self.pk).values("name", "group", "competition_id").first()
        return stored != {"name": self.name, "group": self.group, "competition_id": self.competition_id}

    def save(self, *args, **kwargs) -> None:
        if self.group is None:
            sizes = dict(
                self.competition.teams.exclude(pk=self.pk)
                .exclude(group=None)
                .order_by()
                .values_list("group")
                .annotate(count=models.Count("id"))
            )
            self.group = rules.group_for_new_team(sizes, self.competition.num_groups)
        super().save(*args, **kwargs)


class Gymnast(models.Model):
    """A team member (§4.1). Editable while the competition runs; not deletable with routines."""

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="gymnasts", verbose_name="Mannschaft")
    name = models.CharField("Name", max_length=200)
    gender = models.CharField("Geschlecht", max_length=1, choices=GENDER_CHOICES)

    class Meta:
        verbose_name = "Turner/in"
        verbose_name_plural = "Turner/innen"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        if self.team_id is None:
            return
        _require_not_archived(self.team.competition)
        if self.pk is not None:
            stored = Gymnast.objects.filter(pk=self.pk).values("gender", "team_id").first()
            if stored and self.routines.exists() and (
                stored["gender"] != self.gender or stored["team_id"] != self.team_id
            ):
                raise ValidationError(
                    "Bei Turner/innen mit Übungen können Geschlecht und Mannschaft nicht geändert werden."
                )


class JudgesPanel(models.Model):
    """A women's or men's judges panel with one login (§2.2)."""

    competition = models.ForeignKey(
        Competition, on_delete=models.CASCADE, related_name="judges_panels", verbose_name="Wettkampf"
    )
    name = models.CharField("Name", max_length=200)
    gender = models.CharField("Wertet", max_length=1, choices=GENDER_CHOICES)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="judges_panel",
        verbose_name="Login",
    )

    class Meta:
        verbose_name = "Kampfgericht"
        verbose_name_plural = "Kampfgerichte"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["competition", "name"], name="unique_judges_panel_name"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_gender_display()})"

    def clean(self) -> None:
        if self.competition_id is not None:
            _require_not_archived(self.competition)


class JudgesPanelPair(models.Model):
    """One women's and one men's judges panel that work and move together (§2.2)."""

    competition = models.ForeignKey(
        Competition, on_delete=models.CASCADE, related_name="judges_panel_pairs", verbose_name="Wettkampf"
    )
    name = models.CharField("Name", max_length=200)
    women_panel = models.OneToOneField(
        JudgesPanel,
        on_delete=models.PROTECT,
        related_name="pair_as_women",
        verbose_name="Kampfgericht Turnerinnen",
        limit_choices_to={"gender": Gender.WOMEN},
    )
    men_panel = models.OneToOneField(
        JudgesPanel,
        on_delete=models.PROTECT,
        related_name="pair_as_men",
        verbose_name="Kampfgericht Turner",
        limit_choices_to={"gender": Gender.MEN},
    )

    class Meta:
        verbose_name = "Kampfrichterpaar"
        verbose_name_plural = "Kampfrichterpaare"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["competition", "name"], name="unique_panel_pair_name"),
        ]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        if self.competition_id is None:
            return
        _require_setup(self.competition, "Kampfrichterpaare")
        errors = {}
        for field, gender in (("women_panel", Gender.WOMEN), ("men_panel", Gender.MEN)):
            panel = getattr(self, field, None) if getattr(self, f"{field}_id") else None
            if panel is None:
                continue
            if panel.competition_id != self.competition_id:
                errors[field] = "Das Kampfgericht gehört zu einem anderen Wettkampf."
            elif panel.gender != gender:
                errors[field] = "Das Kampfgericht wertet das andere Geschlecht."
        if errors:
            raise ValidationError(errors)


class PanelPairAssignment(models.Model):
    """Which judges panel pair covers an apparatus pair, for the whole competition (§2.2)."""

    competition = models.ForeignKey(
        Competition, on_delete=models.CASCADE, related_name="panel_pair_assignments", verbose_name="Wettkampf"
    )
    apparatus_pair = models.PositiveSmallIntegerField("Gerätepaar", choices=APPARATUS_PAIR_CHOICES)
    panel_pair = models.ForeignKey(
        JudgesPanelPair, on_delete=models.CASCADE, related_name="assignments", verbose_name="Kampfrichterpaar"
    )

    class Meta:
        verbose_name = "Zuordnung Kampfrichterpaar"
        verbose_name_plural = "Zuordnungen Kampfrichterpaare"
        ordering = ["apparatus_pair"]
        constraints = [
            models.UniqueConstraint(
                fields=["competition", "apparatus_pair"],
                name="one_panel_pair_per_apparatus_pair",
                violation_error_message="Jedes Gerätepaar hat genau ein Kampfrichterpaar.",
            ),
            models.CheckConstraint(
                condition=Q(apparatus_pair__gte=1, apparatus_pair__lte=len(APPARATUS_PAIRS)),
                name="apparatus_pair_in_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_apparatus_pair_display()}: {self.panel_pair}"

    def clean(self) -> None:
        if self.competition_id is None:
            return
        _require_setup(self.competition, "Zuordnungen von Kampfrichterpaaren")
        if self.panel_pair_id and self.panel_pair.competition_id != self.competition_id:
            raise ValidationError({"panel_pair": "Das Kampfrichterpaar gehört zu einem anderen Wettkampf."})


class Routine(models.Model):
    """One routine of a gymnast on an apparatus, with its score (§4.3, §5).

    The id is generated by the judge's tablet, so that resent submissions are
    idempotent (§10). Scores are stored in thousandths of a point.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    gymnast = models.ForeignKey(
        Gymnast, on_delete=models.PROTECT, related_name="routines", verbose_name="Turner/in"
    )
    apparatus = models.CharField("Gerät", max_length=4, choices=APPARATUS_CHOICES)
    difficulty = models.IntegerField("D")
    execution = models.IntegerField("E")
    neutral = models.IntegerField("Neutrale Abzüge", default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Übung"
        verbose_name_plural = "Übungen"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["gymnast", "apparatus"],
                name="one_routine_per_gymnast_and_apparatus",
                violation_error_message="Diese Person hat an diesem Gerät bereits eine Übung.",
            ),
            models.CheckConstraint(condition=Q(difficulty__gte=0), name="difficulty_not_negative"),
            models.CheckConstraint(
                condition=Q(execution__gte=0, execution__lte=rules.MAX_EXECUTION), name="execution_in_range"
            ),
            models.CheckConstraint(condition=Q(neutral__gte=0), name="neutral_not_negative"),
        ]

    def __str__(self) -> str:
        return f"{self.gymnast} – {Apparatus(self.apparatus).label}"

    @property
    def total(self) -> int:
        return rules.routine_total(self.difficulty, self.execution, self.neutral)

    @property
    def team(self) -> Team:
        return self.gymnast.team

    @property
    def rotation(self) -> int:
        """The rotation follows from the team's group and the apparatus (§4.3)."""
        return rules.rotation_of_routine(self.gymnast.team.group, Apparatus(self.apparatus))

    def clean(self) -> None:
        if self.gymnast_id is None or not self.apparatus:
            return
        _require_not_archived(self.gymnast.team.competition)
        existing = list(
            Routine.objects.filter(gymnast__team_id=self.gymnast.team_id, apparatus=self.apparatus)
            .exclude(pk=self.pk)
            .values_list("gymnast_id", flat=True)
        )
        try:
            rules.check_routine_allowed(
                Apparatus(self.apparatus), self.gymnast_id, Gender(self.gymnast.gender), existing
            )
            if None not in (self.difficulty, self.execution, self.neutral):
                rules.check_scores(self.difficulty, self.execution, self.neutral)
        except RuleViolation as error:
            raise ValidationError(str(error)) from None
