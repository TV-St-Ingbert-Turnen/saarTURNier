"""Apparatus, schedule and team distribution (spec §3)."""

import pytest

from competition.rules import (
    APPARATUS_PAIRS,
    RESULT_COLUMNS,
    column_apparatus,
    NUM_ROTATIONS,
    Apparatus,
    Gender,
    RuleViolation,
    apparatus_in_use,
    distribute_teams,
    group_for_new_team,
    group_on_pair,
    groups_balanced,
    pair_for_group,
    pairs_in_use,
    rotation_for,
    rotation_of_routine,
)


def test_there_are_8_gender_specific_apparatus_in_4_pairs():
    assert len(Apparatus) == 8
    assert sorted(APPARATUS_PAIRS) == [1, 2, 3, 4]
    for number, pair in APPARATUS_PAIRS.items():
        assert pair.women.gender == Gender.WOMEN
        assert pair.men.gender == Gender.MEN
        assert pair.women.pair == pair.men.pair == number


def test_pair_order_follows_spec():
    assert APPARATUS_PAIRS[3].apparatus == (Apparatus.UNEVEN_BARS, Apparatus.HORIZONTAL_BAR)
    assert APPARATUS_PAIRS[4].apparatus == (Apparatus.BALANCE_BEAM, Apparatus.PARALLEL_BARS)


@pytest.mark.parametrize(
    ("group", "expected_pairs"),
    [(1, [1, 2, 3, 4]), (2, [2, 3, 4, 1]), (3, [3, 4, 1, 2]), (4, [4, 1, 2, 3])],
)
def test_group_starts_on_its_pair_and_moves_on(group, expected_pairs):
    assert [pair_for_group(group, r) for r in range(1, NUM_ROTATIONS + 1)] == expected_pairs


@pytest.mark.parametrize("num_groups", [1, 2, 3, 4])
def test_every_group_visits_every_pair_exactly_once(num_groups):
    for group in range(1, num_groups + 1):
        visited = [pair_for_group(group, r) for r in range(1, NUM_ROTATIONS + 1)]
        assert sorted(visited) == [1, 2, 3, 4]


@pytest.mark.parametrize("num_groups", [1, 2, 3, 4])
def test_groups_are_never_on_the_same_pair(num_groups):
    for rotation in range(1, NUM_ROTATIONS + 1):
        assert len(pairs_in_use(num_groups, rotation)) == num_groups


def test_rotation_for_is_the_inverse_of_pair_for_group():
    for group in range(1, 5):
        for rotation in range(1, NUM_ROTATIONS + 1):
            assert rotation_for(group, pair_for_group(group, rotation)) == rotation


def test_idle_pairs_with_two_groups():
    assert pairs_in_use(2, 1) == {1, 2}
    assert group_on_pair(2, 1, 3) is None
    assert group_on_pair(2, 1, 2) == 2
    assert Apparatus.UNEVEN_BARS not in apparatus_in_use(2, 1)


def test_rotation_of_routine_follows_from_group_and_apparatus():
    assert rotation_of_routine(team_group=2, apparatus=Apparatus.FLOOR_MEN) == 4
    assert rotation_of_routine(team_group=1, apparatus=Apparatus.PARALLEL_BARS) == 4


@pytest.mark.parametrize("num_groups", [0, 5])
def test_number_of_groups_is_limited(num_groups):
    with pytest.raises(RuleViolation):
        pairs_in_use(num_groups, 1)


def test_invalid_rotation_is_rejected():
    with pytest.raises(RuleViolation):
        pair_for_group(1, 5)


@pytest.mark.parametrize(("num_teams", "num_groups"), [(15, 4), (7, 3), (2, 2), (1, 4), (8, 4)])
def test_teams_are_distributed_evenly(num_teams, num_groups):
    groups = distribute_teams(list(range(num_teams)), num_groups)
    sizes = {group: len(teams) for group, teams in groups.items()}
    assert sum(sizes.values()) == num_teams
    assert groups_balanced(sizes, num_groups)


def test_groups_balanced_detects_imbalance():
    assert not groups_balanced({1: 5, 2: 3}, 2)
    assert not groups_balanced({1: 2}, 2)  # group 2 is empty


def test_new_team_goes_to_the_smallest_group():
    assert group_for_new_team({1: 3, 2: 2, 3: 3}, 3) == 2
    assert group_for_new_team({1: 2, 2: 2}, 2) == 1  # tie: lowest number
    assert group_for_new_team({}, 4) == 1
    assert group_for_new_team({1: 1, 2: 1}, 3) == 3  # group 3 is still empty


def test_result_columns_cover_every_apparatus_once_in_spec_order():
    names = [name for name, _ in RESULT_COLUMNS]
    assert names == ["Boden", "Sprung", "Barren", "Reck", "Stufenbarren", "Schwebebalken"]
    assert sorted(a for _, group in RESULT_COLUMNS for a in group) == sorted(Apparatus)


def test_column_apparatus_depends_on_gender():
    assert column_apparatus(0, Gender.WOMEN) == Apparatus.FLOOR_WOMEN
    assert column_apparatus(0, Gender.MEN) == Apparatus.FLOOR_MEN
    assert column_apparatus(2, Gender.WOMEN) is None  # parallel bars: men only
    assert column_apparatus(4, Gender.WOMEN) == Apparatus.UNEVEN_BARS
