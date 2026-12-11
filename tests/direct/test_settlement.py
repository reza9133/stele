"""Finalization, bond flows, standing and the membership ladder."""

import pytest

from tests.direct.support import (
    APPEAL_BOND, CHARTER_ID, FILING_BOND, HOUR, NOW_TS, REPLY_WINDOW, RULING_WINDOW, CaseSpec, addr,
    advance, at, case_of, check_books, credit, deploy, deposit, file_case, finalize, open_charter,
    reply, rule, ruled_case, ruling, serve, settled_case, standing_of, warp_to,
)


@pytest.fixture
def court(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    founder, pet, resp = actors[0], actors[1], actors[2]
    open_charter(contract, direct_vm, founder)
    return contract, founder, pet, resp


def test_finalize_waits_for_the_appeal_window(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    ruled_case(contract, direct_vm, founder, spec)
    appeal_by = case_of(contract, founder, spec)["appeal_by"]
    direct_vm.warp(at(appeal_by - 1))
    with direct_vm.expect_revert("Appeal window is still open"):
        finalize(contract, direct_vm, resp, founder, spec)
    direct_vm.warp(at(appeal_by))
    finalize(contract, direct_vm, resp, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["status"] == "final" and case["disposition"] == "unappealed"
    assert case["finalized_at"] == appeal_by


def test_anyone_can_finalize_and_only_once(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    ruled_case(contract, direct_vm, founder, spec)
    warp_to(direct_vm, case_of(contract, founder, spec)["appeal_by"])
    finalize(contract, direct_vm, actors[9], founder, spec)
    with direct_vm.expect_revert("already closed"):
        finalize(contract, direct_vm, actors[9], founder, spec)


def test_a_closed_case_accepts_no_further_actions(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    settled_case(contract, direct_vm, founder, spec)
    with direct_vm.expect_revert():
        reply(contract, direct_vm, founder, spec)
    with direct_vm.expect_revert("not awaiting a ruling"):
        rule(contract, direct_vm, founder, spec)
    deposit(contract, direct_vm, resp, APPEAL_BOND)
    direct_vm.sender = resp
    with direct_vm.expect_revert("Appeal window is closed"):
        contract.appeal_case(addr(founder), CHARTER_ID, spec.case_id)
    with direct_vm.expect_revert("no longer be withdrawn"):
        direct_vm.sender = pet
        contract.withdraw_case(addr(founder), CHARTER_ID, spec.case_id)


def test_an_unruled_case_lapses_at_the_ruling_deadline(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    rule_by = case_of(contract, founder, spec)["rule_by"]
    assert rule_by == NOW_TS + REPLY_WINDOW + RULING_WINDOW
    direct_vm.warp(at(rule_by - 1))
    with direct_vm.expect_revert("still open for a ruling"):
        finalize(contract, direct_vm, pet, founder, spec)
    direct_vm.warp(at(rule_by))
    finalize(contract, direct_vm, resp, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["disposition"] == "unruled" and case["final_verdict"] == "unruled"
    assert credit(contract, pet) == FILING_BOND
    assert standing_of(contract, founder, resp)["strikes"] == 0
    assert contract.get_charter(addr(founder), CHARTER_ID)["precedent_count"] == 0
    check_books(contract, actors, [(founder, CHARTER_ID)])


# ----------------------------------------------------------------------- bond flows
@pytest.mark.parametrize("verdict,cited,refunded_to_petitioner", [
    ("violation", [1], True),
    ("no_violation", [1], True),
    ("facts_in_dispute", [], True),
    ("inadmissible", [], False),
])
def test_filing_bond_flow_per_verdict(direct_vm, court, actors, verdict, cited, refunded_to_petitioner):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp, verdict=ruling(verdict, cited=cited))
    settled_case(contract, direct_vm, founder, spec)
    assert credit(contract, pet) == (FILING_BOND if refunded_to_petitioner else 0)
    assert credit(contract, resp) == (0 if refunded_to_petitioner else FILING_BOND)
    assert contract.get_accounting()["total_locked_bonds"] == 0
    check_books(contract, actors, [(founder, CHARTER_ID)])


def test_inadmissible_compensation_is_recorded_in_standing(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp, verdict=ruling("inadmissible", cited=[]))
    settled_case(contract, direct_vm, founder, spec)
    petitioner = standing_of(contract, founder, pet)
    assert petitioner["inadmissible_filings"] == 1 and petitioner["bonds_forfeited_wei"] == FILING_BOND
    assert standing_of(contract, founder, resp)["compensation_wei"] == FILING_BOND
    assert standing_of(contract, founder, resp)["strikes"] == 0


def test_standing_counters_for_each_final_verdict(direct_vm, court):
    contract, founder, pet, resp = court
    for name, verdict, cited in (("v", "violation", [1]), ("n", "no_violation", [1]),
                                 ("d", "facts_in_dispute", [])):
        shown = len(contract.get_precedents(addr(founder), CHARTER_ID, [1])["precedents"])
        spec = CaseSpec(name, pet, resp, verdict=ruling(verdict, cited=cited, stances=["not_relevant"] * shown))
        settled_case(contract, direct_vm, founder, spec)
        advance(direct_vm, 60)
    respondent = standing_of(contract, founder, resp)
    assert (respondent["strikes"], respondent["exonerations"], respondent["fact_disputes"]) == (1, 1, 1)
    assert respondent["cases_against"] == 3
    petitioner = standing_of(contract, founder, pet)
    assert petitioner["cases_filed"] == 3 and petitioner["fact_disputes"] == 1


def test_withdrawn_credit_after_settlement_round_trips(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    settled_case(contract, direct_vm, founder, spec)
    direct_vm.sender = pet
    contract.withdraw_credit()
    assert credit(contract, pet) == 0
    check_books(contract, actors, [(founder, CHARTER_ID)])


# ------------------------------------------------------------------ membership ladder
def test_the_membership_ladder_follows_final_strikes(direct_vm, court):
    contract, founder, pet, resp = court
    seen = []
    for index in range(4):
        shown = len(contract.get_precedents(addr(founder), CHARTER_ID, [1])["precedents"])
        spec = CaseSpec(f"s{index}", pet, resp, verdict=ruling("violation", stances=["not_relevant"] * shown))
        settled_case(contract, direct_vm, founder, spec)
        advance(direct_vm, 60)
        seen.append(standing_of(contract, founder, resp)["status"])
    # probation at 2 strikes, suspension at 3 (charter defaults used by the fixtures)
    assert seen == ["good_standing", "probation", "suspended", "suspended"]


def test_open_cases_do_not_count_as_strikes(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    ruled_case(contract, direct_vm, founder, spec)
    assert standing_of(contract, founder, resp)["strikes"] == 0
    assert standing_of(contract, founder, resp)["status"] == "good_standing"


def test_standing_is_isolated_per_charter_and_per_address(direct_vm, court, actors):
    contract, founder, pet, resp = court
    open_charter(contract, direct_vm, actors[5], "other")
    spec = CaseSpec("a", pet, resp)
    settled_case(contract, direct_vm, founder, spec)
    assert standing_of(contract, founder, resp)["strikes"] == 1
    assert standing_of(contract, actors[5], resp, "other")["strikes"] == 0
    assert standing_of(contract, founder, pet)["strikes"] == 0
    assert standing_of(contract, founder, actors[8])["status"] == "good_standing"


def test_thresholds_belong_to_the_charter(direct_vm, court, actors):
    contract, founder, pet, resp = court
    strict = actors[5]
    open_charter(contract, direct_vm, strict, "strict", probation=1, suspension=1)
    spec = CaseSpec("a", pet, resp)
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, strict, spec, charter_id="strict")
    warp_to(direct_vm, case_of(contract, strict, spec, "strict")["reply_by"])
    rule(contract, direct_vm, strict, spec, charter_id="strict")
    warp_to(direct_vm, case_of(contract, strict, spec, "strict")["appeal_by"])
    finalize(contract, direct_vm, pet, strict, spec, "strict")
    assert standing_of(contract, strict, resp, "strict")["status"] == "suspended"
    assert standing_of(contract, founder, resp)["status"] == "good_standing"


# --------------------------------------------------------------------------- listing
def test_listing_reflects_the_lifecycle(direct_vm, court):
    contract, founder, pet, resp = court
    one = CaseSpec("one", pet, resp)
    two = CaseSpec("two", pet, resp, verdict=ruling("no_violation", stances=["not_relevant"]))
    settled_case(contract, direct_vm, founder, one)
    ruled_case(contract, direct_vm, founder, two)
    entries = contract.list_cases(addr(founder), CHARTER_ID, 0, 20)["entries"]
    assert [(e["case_id"], e["status"], e["verdict"], e["final_verdict"]) for e in entries] == [
        ("C-two", "ruled", "no_violation", ""),
        ("C-one", "final", "violation", "violation"),
    ]
    charter = contract.get_charter(addr(founder), CHARTER_ID)
    assert (charter["case_count"], charter["final_count"], charter["precedent_count"]) == (2, 1, 1)
