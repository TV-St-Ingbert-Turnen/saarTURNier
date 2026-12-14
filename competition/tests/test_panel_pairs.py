"""Judges panel pairs and the fairness invariant (spec §2.2)."""

import pytest

from competition.rules import (
    concurrent_pairs,
    min_panel_pairs,
    panel_pair_route,
    validate_panel_pair_assignment,
)


@pytest.mark.parametrize(("num_groups", "needed"), [(4, 4), (3, 4), (2, 2), (1, 1)])
def test_needed_panel_pairs_match_spec_table(num_groups, needed):
    assert min_panel_pairs(num_groups) == needed


def test_with_two_groups_floor_and_bars_never_run_together():
    conflicts = concurrent_pairs(2)
    assert frozenset({1, 3}) not in conflicts
    assert frozenset({2, 4}) not in conflicts
    assert frozenset({1, 2}) in conflicts


def test_valid_assignment_with_two_groups():
    assignment = {1: "A", 3: "A", 2: "B", 4: "B"}
    assert validate_panel_pair_assignment(2, assignment) == []


def test_panel_pair_moves_between_its_pairs():
    assignment = {1: "A", 3: "A", 2: "B", 4: "B"}
    assert panel_pair_route(2, assignment, "A") == {1: 1, 2: 3, 3: 3, 4: 1}
    assert panel_pair_route(2, assignment, "B") == {1: 2, 2: 2, 3: 4, 4: 4}


def test_one_group_one_panel_pair_follows_the_group():
    assignment = dict.fromkeys([1, 2, 3, 4], "A")
    assert validate_panel_pair_assignment(1, assignment) == []
    assert panel_pair_route(1, assignment, "A") == {1: 1, 2: 2, 3: 3, 4: 4}


def test_shared_panel_pair_on_concurrent_pairs_is_rejected():
    assignment = {1: "A", 2: "A", 3: "B", 4: "B"}
    problems = validate_panel_pair_assignment(2, assignment)
    assert len(problems) == 2  # 1+2 in rotation 1, 3+4 in rotation 3


@pytest.mark.parametrize("num_groups", [3, 4])
def test_three_or_four_groups_need_distinct_panel_pairs(num_groups):
    assignment = {1: "A", 2: "B", 3: "C", 4: "A"}
    assert validate_panel_pair_assignment(num_groups, assignment)
    distinct = {1: "A", 2: "B", 3: "C", 4: "D"}
    assert validate_panel_pair_assignment(num_groups, distinct) == []


def test_missing_assignment_is_reported():
    problems = validate_panel_pair_assignment(4, {1: "A", 2: "B", 3: "C"})
    assert len(problems) == 1


def test_panel_pair_without_work_in_a_rotation():
    # 3 groups: pair 4 is idle in rotation 1, so its panel pair has nothing to judge.
    assignment = {1: "A", 2: "B", 3: "C", 4: "D"}
    assert panel_pair_route(3, assignment, "D")[1] is None
