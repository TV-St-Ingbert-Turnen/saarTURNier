"""Aggregation, counting routines, ranking and best per apparatus (spec §8, §9.2, §9.5)."""

from competition.rules import (
    Apparatus,
    ScoredRoutine,
    best_per_apparatus,
    counting_routines,
    published_routines,
    standings,
)

FX_W = Apparatus.FLOOR_WOMEN
FX_M = Apparatus.FLOOR_MEN
VT_W = Apparatus.VAULT_WOMEN


def routine(routine_id, team, apparatus, total, execution=0, difficulty=0):
    return ScoredRoutine(routine_id, team, apparatus, total, execution, difficulty)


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


# --- Equal scores: which routines count (§8) -------------------------------------


def test_equal_totals_higher_e_counts():
    routines = [
        routine("best", "A", FX_W, 12000, execution=8000, difficulty=4000),
        routine("low_e", "A", FX_W, 11500, execution=7900, difficulty=3600),
        routine("high_e", "A", FX_W, 11500, execution=8200, difficulty=3300),
    ]
    assert counting_routines(routines) == {"best", "high_e"}


def test_equal_totals_and_e_higher_d_counts():
    # Same Total and E: the higher D came with a higher neutral deduction.
    routines = [
        routine("best", "A", FX_W, 12000, execution=8000, difficulty=4000),
        routine("low_d", "A", FX_W, 11500, execution=8000, difficulty=3500),
        routine("high_d", "A", FX_W, 11500, execution=8000, difficulty=3800),
    ]
    assert counting_routines(routines) == {"best", "high_d"}


def test_fully_equal_scores_first_entered_counts():
    routines = [
        routine("best", "A", FX_W, 12000, execution=8000, difficulty=4000),
        routine("first", "A", FX_W, 11500, execution=8000, difficulty=3500),
        routine("second", "A", FX_W, 11500, execution=8000, difficulty=3500),
    ]
    assert counting_routines(routines) == {"best", "first"}


def test_tie_break_does_not_change_team_total():
    by_e = [
        routine("a", "A", FX_W, 11500, execution=8200),
        routine("b", "A", FX_W, 11500, execution=7900),
        routine("c", "A", FX_W, 11500, execution=8000),
    ]
    assert counting_routines(by_e) == {"a", "c"}
    assert standings(["A"], by_e)[0].total == 23000


# --- Best per apparatus (§9.5) -----------------------------------------------------


def test_best_per_apparatus_top_three_in_order():
    routines = [routine(f"r{n}", "A", FX_W, 10000 + n * 100) for n in range(5)]
    best = best_per_apparatus(routines)
    assert [(p.place, p.routine.routine) for p in best[FX_W]] == [(1, "r4"), (2, "r3"), (3, "r2")]


def test_best_per_apparatus_lists_all_apparatus_women_first():
    best = best_per_apparatus([routine("r", "A", FX_M, 10000)])
    assert list(best) == list(Apparatus)
    assert list(best)[:4] == [FX_W, VT_W, Apparatus.UNEVEN_BARS, Apparatus.BALANCE_BEAM]
    assert best[FX_W] == []
    assert [p.routine.routine for p in best[FX_M]] == ["r"]


def test_best_per_apparatus_breaks_ties_by_e_then_d():
    routines = [
        routine("low_e", "A", FX_W, 12000, execution=7900, difficulty=4100),
        routine("high_e", "B", FX_W, 12000, execution=8100, difficulty=3900),
        routine("high_d", "C", FX_W, 11000, execution=8000, difficulty=3500),
        routine("low_d", "D", FX_W, 11000, execution=8000, difficulty=3000),
    ]
    best = best_per_apparatus(routines)[FX_W]
    assert [(p.place, p.routine.routine) for p in best] == [(1, "high_e"), (2, "low_e"), (3, "high_d")]


def test_best_per_apparatus_shares_places_and_may_list_more_than_three():
    routines = [
        routine("first", "A", FX_W, 13000, execution=8000, difficulty=5000),
        routine("tie1", "A", FX_W, 12000, execution=8000, difficulty=4000),
        routine("tie2", "B", FX_W, 12000, execution=8000, difficulty=4000),
        routine("tie3", "C", FX_W, 12000, execution=8000, difficulty=4000),
        routine("fifth", "D", FX_W, 11000, execution=8000, difficulty=3000),
    ]
    best = best_per_apparatus(routines)[FX_W]
    assert [(p.place, p.routine.routine) for p in best] == [(1, "first"), (2, "tie1"), (2, "tie2"), (2, "tie3")]


def test_best_per_apparatus_shared_third_place_is_listed():
    routines = [
        routine("a", "A", FX_W, 13000),
        routine("b", "A", FX_W, 12500),
        routine("c", "B", FX_W, 12000, execution=8000),
        routine("d", "C", FX_W, 12000, execution=8000),
    ]
    best = best_per_apparatus(routines)[FX_W]
    assert [p.place for p in best] == [1, 2, 3, 3]
