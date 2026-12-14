"""Aggregation, counting routines and ranking (spec §8, §9.2)."""

from competition.rules import (
    Apparatus,
    ScoredRoutine,
    counting_routines,
    published_routines,
    standings,
)

FX_W = Apparatus.FLOOR_WOMEN
FX_M = Apparatus.FLOOR_MEN
VT_W = Apparatus.VAULT_WOMEN


def routine(routine_id, team, apparatus, total):
    return ScoredRoutine(routine_id, team, apparatus, total)


def test_best_two_of_three_count():
    routines = [
        routine("r1", "A", FX_W, 11000),
        routine("r2", "A", FX_W, 12000),
        routine("r3", "A", FX_W, 10000),
    ]
    assert counting_routines(routines) == {"r1", "r2"}


def test_one_or_two_routines_all_count():
    routines = [routine("r1", "A", FX_W, 11000), routine("r2", "A", FX_M, 9000)]
    assert counting_routines(routines) == {"r1", "r2"}


def test_counting_is_per_team_and_apparatus():
    routines = [
        routine("a1", "A", FX_W, 11000),
        routine("a2", "A", FX_W, 12000),
        routine("a3", "A", FX_W, 10000),
        routine("b1", "B", FX_W, 5000),
    ]
    assert counting_routines(routines) == {"a1", "a2", "b1"}


def test_pair_result_adds_women_and_men():
    routines = [
        routine("w1", "A", FX_W, 11000),
        routine("w2", "A", FX_W, 12000),
        routine("w3", "A", FX_W, 10000),
        routine("m1", "A", FX_M, 9000),
        routine("v1", "A", VT_W, 13000),
    ]
    [team] = standings(["A"], routines)
    assert team.pair_totals == {1: 32000, 2: 13000, 3: 0, 4: 0}
    assert team.total == 45000


def test_teams_without_routines_get_zero():
    result = standings(["A", "B"], [routine("r1", "A", FX_W, 11000)])
    assert [(s.team, s.total, s.rank) for s in result] == [("A", 11000, 1), ("B", 0, 2)]


def test_equal_totals_share_a_rank():
    routines = [
        routine("a", "A", FX_W, 12000),
        routine("b", "B", FX_W, 12000),
        routine("c", "C", FX_W, 11000),
    ]
    result = standings(["A", "B", "C"], routines)
    assert [(s.team, s.rank) for s in result] == [("A", 1), ("B", 1), ("C", 3)]


def test_published_routines_up_to_selected_rotation():
    # 2 groups: team A in group 1 does Floor in rotation 1, Vault in rotation 2.
    # Team B in group 2 does Vault in rotation 1, Floor in rotation 4.
    team_groups = {"A": 1, "B": 2}
    routines = [
        routine("a_fx", "A", FX_W, 11000),
        routine("a_vt", "A", VT_W, 12000),
        routine("b_vt", "B", VT_W, 13000),
        routine("b_fx", "B", FX_W, 10000),
    ]
    after_1 = published_routines(routines, team_groups, up_to_rotation=1)
    assert {r.routine for r in after_1} == {"a_fx", "b_vt"}
    after_2 = published_routines(routines, team_groups, up_to_rotation=2)
    assert {r.routine for r in after_2} == {"a_fx", "a_vt", "b_vt"}
    assert len(published_routines(routines, team_groups, up_to_rotation=4)) == 4
    assert published_routines(routines, team_groups, up_to_rotation=0) == []
