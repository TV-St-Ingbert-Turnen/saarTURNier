"""Routine limits and score input (spec §4, §5)."""

import pytest

from competition.rules import (
    Apparatus,
    Gender,
    RuleViolation,
    ScoreField,
    check_gymnast_deletable,
    check_routine_allowed,
    format_score,
    parse_routine_scores,
    parse_score,
    routine_total,
)

FLOOR_W = Apparatus.FLOOR_WOMEN


def test_up_to_three_routines_are_allowed():
    for existing in ([], ["a"], ["a", "b"]):
        check_routine_allowed(FLOOR_W, "new", Gender.WOMEN, existing)


def test_fourth_routine_is_blocked():
    with pytest.raises(RuleViolation, match="bereits 3"):
        check_routine_allowed(FLOOR_W, "d", Gender.WOMEN, ["a", "b", "c"])


def test_second_routine_of_same_gymnast_is_blocked():
    with pytest.raises(RuleViolation, match="bereits eine Übung"):
        check_routine_allowed(FLOOR_W, "a", Gender.WOMEN, ["a"])


def test_gymnast_must_match_apparatus_gender():
    with pytest.raises(RuleViolation, match="nur für Geschlecht „weiblich“"):
        check_routine_allowed(FLOOR_W, "m", Gender.MEN, [])
    check_routine_allowed(Apparatus.FLOOR_MEN, "m", Gender.MEN, [])


def test_gymnast_with_routines_cannot_be_deleted():
    check_gymnast_deletable(has_routines=False)
    with pytest.raises(RuleViolation):
        check_gymnast_deletable(has_routines=True)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("8.75", 8750), ("8,75", 8750), (" 3 ", 3000), ("0", 0), ("8.750", 8750), ("10.0", 10000)],
)
def test_parse_score(text, expected):
    assert parse_score(text, ScoreField.EXECUTION) == expected


@pytest.mark.parametrize("text", ["8.755", "abc", "", "nan", "inf"])
def test_parse_score_rejects_invalid_input(text):
    with pytest.raises(RuleViolation):
        parse_score(text, ScoreField.DIFFICULTY)



def test_empty_routine_inputs_count_as_zero_but_one_is_needed():
    """D, E and neutral deductions may all be 0, so one entered value is enough (§5.1)."""
    assert parse_routine_scores("", "8,5", "") == (0, 8500, 0)
    assert parse_routine_scores("0", "", None) == (0, 0, 0)
    with pytest.raises(RuleViolation, match="mindestens einen Wert"):
        parse_routine_scores("", " ", None)
    with pytest.raises(RuleViolation, match="Nachkommastellen"):
        parse_routine_scores("", "8.755", "")

def test_total_is_d_plus_e_minus_neutral():
    assert routine_total(3000, 8800, 0) == 11800
    assert routine_total(3000, 8800, 300) == 11500


def test_total_below_zero_counts_as_zero():
    assert routine_total(0, 500, 1000) == 0


@pytest.mark.parametrize(("d", "e", "n"), [(-1, 5000, 0), (0, 10001, 0), (0, -1, 0), (0, 5000, -1)])
def test_out_of_range_scores_are_rejected(d, e, n):
    with pytest.raises(RuleViolation):
        routine_total(d, e, n)


def test_format_score():
    assert format_score(11800) == "11.80"
    assert format_score(0) == "0.00"
    assert format_score(192600) == "192.60"
