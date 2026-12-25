"""Competition, rotation and apparatus states (spec §6, §7)."""

import pytest

from competition.rules import (
    APPARATUS_PAIRS,
    Apparatus,
    ApparatusState,
    CompetitionState,
    CompetitionStatus,
    RotationState,
    RuleViolation,
    apparatus_in_use,
    check_ready_to_start,
)

JUDGES_2_GROUPS = {"KG 1 w": 1, "KG 1 m": 2, "KG 2 w": 1, "KG 2 m": 1}


def started(num_groups: int = 2) -> CompetitionStatus:
    return CompetitionStatus(num_groups).start(setup_problems=[])


def complete_all(status: CompetitionStatus) -> CompetitionStatus:
    for apparatus in apparatus_in_use(status.num_groups, status.active_rotation):
        status = status.complete_apparatus(apparatus)
    return status


def test_setup_has_only_pending_rotations():
    status = CompetitionStatus(2)
    assert status.state == CompetitionState.SETUP
    assert all(status.rotation_state(r) == RotationState.PENDING for r in range(1, 5))
    assert status.active_rotation is None
    assert status.setup_editable


def test_starting_the_competition_starts_rotation_1_and_locks_setup():
    status = started()
    assert status.state == CompetitionState.RUNNING
    assert status.active_rotation == 1
    assert status.rotation_state(1) == RotationState.ACTIVE
    assert status.rotation_state(2) == RotationState.PENDING
    assert not status.setup_editable


def test_start_requires_a_ready_setup():
    with pytest.raises(RuleViolation, match="noch nicht starten"):
        CompetitionStatus(2).start(setup_problems=["Problem"])
    with pytest.raises(RuleViolation):
        started().start(setup_problems=[])


def test_check_ready_to_start():
    assert check_ready_to_start(2, {"t1": 1, "t2": 2}, JUDGES_2_GROUPS) == []
    assert check_ready_to_start(2, {}, JUDGES_2_GROUPS)
    assert check_ready_to_start(2, {"t1": 1, "t2": None}, JUDGES_2_GROUPS)


def test_every_judges_panel_needs_a_judge_to_start():
    problems = check_ready_to_start(2, {"t1": 1}, JUDGES_2_GROUPS | {"KG 2 m": 0})
    assert problems == ["KG 2 m: noch keine Kampfrichter/innen eingetragen."]


def test_judges_panels_must_match_the_number_of_groups():
    assert check_ready_to_start(4, {"t1": 1}, JUDGES_2_GROUPS)


def test_apparatus_states_follow_rotation_states():
    status = CompetitionStatus(2)
    assert status.apparatus_state(1, Apparatus.FLOOR_WOMEN) == ApparatusState.INACTIVE
    status = started()
    assert status.apparatus_state(1, Apparatus.FLOOR_WOMEN) == ApparatusState.OPEN
    assert status.apparatus_state(2, Apparatus.VAULT_MEN) == ApparatusState.INACTIVE
    assert status.apparatus_state(1, Apparatus.UNEVEN_BARS) is None  # idle with 2 groups


def test_judges_may_edit_only_open_apparatus_of_active_rotation():
    status = started()
    assert status.judges_may_edit(Apparatus.FLOOR_WOMEN)
    assert not status.judges_may_edit(Apparatus.UNEVEN_BARS)  # idle
    status = status.complete_apparatus(Apparatus.FLOOR_WOMEN)
    assert not status.judges_may_edit(Apparatus.FLOOR_WOMEN)
    assert not CompetitionStatus(2).judges_may_edit(Apparatus.FLOOR_WOMEN)


def test_complete_and_reopen_a_single_apparatus():
    status = started().complete_apparatus(Apparatus.FLOOR_WOMEN)
    assert status.apparatus_state(1, Apparatus.FLOOR_WOMEN) == ApparatusState.COMPLETED
    assert status.apparatus_state(1, Apparatus.FLOOR_MEN) == ApparatusState.OPEN
    assert not status.pair_completed(1, 1)
    status = status.reopen_apparatus(Apparatus.FLOOR_WOMEN)
    assert status.apparatus_state(1, Apparatus.FLOOR_WOMEN) == ApparatusState.OPEN


def test_invalid_apparatus_transitions_are_rejected():
    status = started()
    with pytest.raises(RuleViolation, match="nicht belegt"):
        status.complete_apparatus(Apparatus.UNEVEN_BARS)
    with pytest.raises(RuleViolation, match="nicht abgeschlossen"):
        status.reopen_apparatus(Apparatus.FLOOR_WOMEN)
    status = status.complete_apparatus(Apparatus.FLOOR_WOMEN)
    with pytest.raises(RuleViolation, match="bereits abgeschlossen"):
        status.complete_apparatus(Apparatus.FLOOR_WOMEN)
    with pytest.raises(RuleViolation, match="kein Durchgang"):
        CompetitionStatus(2).complete_apparatus(Apparatus.FLOOR_WOMEN)


def test_pair_is_completed_only_when_both_apparatus_are():
    status = started()
    pair = APPARATUS_PAIRS[1]
    status = status.complete_apparatus(pair.women)
    assert not status.pair_completed(1, 1)
    status = status.complete_apparatus(pair.men)
    assert status.pair_completed(1, 1)


def test_rotation_ends_only_when_ready():
    status = started()
    assert not status.ready_to_end
    with pytest.raises(RuleViolation, match="erst beendet"):
        status.end_rotation()
    status = complete_all(status)
    assert status.ready_to_end


def test_ending_a_rotation_publishes_it_and_starts_the_next():
    status = complete_all(started()).end_rotation()
    assert status.rotation_state(1) == RotationState.COMPLETED
    assert status.latest_published_rotation == 1
    assert status.active_rotation == 2
    assert status.apparatus_state(2, Apparatus.VAULT_WOMEN) == ApparatusState.OPEN
    assert status.apparatus_state(1, Apparatus.FLOOR_WOMEN) == ApparatusState.COMPLETED


def test_completed_rotation_is_irreversible():
    status = complete_all(started()).end_rotation()
    assert not status.judges_may_edit(Apparatus.FLOOR_WOMEN)
    with pytest.raises(RuleViolation, match="nicht abgeschlossen"):
        # Floor (women) is not in use in rotation 2 with 2 groups; reopening applies to
        # the active rotation only, so rotation 1 can never be reopened.
        status.reopen_apparatus(Apparatus.FLOOR_WOMEN)


@pytest.mark.parametrize("num_groups", [1, 2, 3, 4])
def test_full_competition_and_close(num_groups):
    status = started(num_groups)
    with pytest.raises(RuleViolation):
        status.close()
    for rotation in range(1, 5):
        assert status.active_rotation == rotation
        status = complete_all(status).end_rotation()
    assert status.active_rotation is None
    # The last rotation stays hidden until the final results are published (§9.1) ...
    assert status.latest_published_rotation == 3
    assert status.awaiting_final_publication
    with pytest.raises(RuleViolation):
        status.close()
    status = status.publish_final()
    assert status.latest_published_rotation == 4
    assert not status.awaiting_final_publication
    with pytest.raises(RuleViolation):
        status.publish_final()  # once only
    # ... and closing comes after that.
    status = status.close()
    assert status.state == CompetitionState.ARCHIVED
    assert all(status.rotation_state(r) == RotationState.COMPLETED for r in range(1, 5))


def test_completing_with_zero_routines_is_allowed():
    # The state model does not look at routines at all; completing is always allowed while OPEN.
    status = started().complete_apparatus(Apparatus.VAULT_MEN)
    assert status.apparatus_state(1, Apparatus.VAULT_MEN) == ApparatusState.COMPLETED
