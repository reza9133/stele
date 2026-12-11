"""One blind appeal: who may appeal, how it resolves, and where the bonds go."""

import pytest

from tests.direct.support import (
    APPEAL_BOND, APPEAL_HEAD, APPEAL_WINDOW, CHARTER_ID, FILING_BOND, HOUR, NOW_TS, RULING_WINDOW,
    CaseSpec, addr, advance, appeal, at, case_of, check_books, credit, deploy, deposit, finalize,
    open_charter, rule, rule_appeal, ruled_case, ruling, serve, standing_of, warp_to,
)

FIRST_HOLDING = "FIRSTHOLDING the first judge's private reasoning."


@pytest.fixture
def court(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    founder, pet, resp = actors[0], actors[1], actors[2]
    open_charter(contract, direct_vm, founder)
    return contract, founder, pet, resp


def make(contract, direct_vm, founder, pet, resp, first, second, name="a", **kwargs):
    spec = CaseSpec(name, pet, resp, verdict=first, appeal_verdict=second, **kwargs)
    ruled_case(contract, direct_vm, founder, spec)
    return spec


# ---------------------------------------------------------------------------- rights
@pytest.mark.parametrize("verdict,cited,adverse", [
    ("violation", [1], "resp"),
    ("no_violation", [1], "pet"),
    ("inadmissible", [], "pet"),
    ("facts_in_dispute", [], "pet"),
])
def test_only_the_adverse_party_may_appeal(direct_vm, court, actors, verdict, cited, adverse):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling(verdict, cited=cited), None)
    winner, loser = (pet, resp) if adverse == "resp" else (resp, pet)
    for outsider in (winner, founder, actors[6]):
        deposit(contract, direct_vm, outsider, APPEAL_BOND)
        direct_vm.sender = outsider
        with direct_vm.expect_revert("Only the adverse party"):
            contract.appeal_case(addr(founder), CHARTER_ID, spec.case_id)
    appeal(contract, direct_vm, founder, spec, loser)
    case = case_of(contract, founder, spec)
    assert case["status"] == "appealed" and case["appellant"] == addr(loser)
    assert case["appeal_bond_wei"] == APPEAL_BOND and case["appealed_at"] == NOW_TS + HOUR
    assert case["appeal_rule_by"] == case["appealed_at"] + RULING_WINDOW
    assert standing_of(contract, founder, loser)["appeals_filed"] == 1


def test_appeal_requires_the_bond_in_credit(direct_vm, court):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation"), None)
    deposit(contract, direct_vm, resp, APPEAL_BOND - 1)
    direct_vm.sender = resp
    with direct_vm.expect_revert("Insufficient available credit"):
        contract.appeal_case(addr(founder), CHARTER_ID, spec.case_id)
    assert case_of(contract, founder, spec)["status"] == "ruled"


def test_appeal_window_boundaries(direct_vm, court):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation"), None)
    appeal_by = case_of(contract, founder, spec)["appeal_by"]
    warp_to(direct_vm, appeal_by)
    with direct_vm.expect_revert("Appeal window is closed"):
        appeal(contract, direct_vm, founder, spec, resp)
    direct_vm.warp(at(appeal_by - 1))
    appeal(contract, direct_vm, founder, spec, resp)


def test_a_case_cannot_be_appealed_before_it_is_ruled_or_twice(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    serve(direct_vm, [spec])
    from tests.direct.support import file_case
    file_case(contract, direct_vm, founder, spec)
    with direct_vm.expect_revert("Appeal window is closed"):
        appeal(contract, direct_vm, founder, spec, resp)
    other = make(contract, direct_vm, founder, pet, resp, ruling("violation"), None, name="b")
    appeal(contract, direct_vm, founder, other, resp)
    with direct_vm.expect_revert("Appeal window is closed"):
        appeal(contract, direct_vm, founder, other, resp)


def test_appeal_locks_the_bond_without_touching_the_filing_bond(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation"), None)
    appeal(contract, direct_vm, founder, spec, resp)
    accounting = contract.get_accounting()
    assert accounting["total_locked_bonds"] == FILING_BOND + APPEAL_BOND
    assert credit(contract, resp) == 0
    check_books(contract, actors, [(founder, CHARTER_ID)])


# --------------------------------------------------------------------------- outcomes
def test_an_affirmed_appeal_forfeits_the_appeal_bond_to_the_other_side(direct_vm, court, actors):
    contract, founder, pet, resp = court
    first = ruling("violation", holding=FIRST_HOLDING)
    spec = make(contract, direct_vm, founder, pet, resp, first, ruling("violation", confidence=81))
    appeal(contract, direct_vm, founder, spec, resp)
    rule_appeal(contract, direct_vm, founder, spec, caller=resp)
    case = case_of(contract, founder, spec)
    assert case["status"] == "final" and case["disposition"] == "affirmed"
    assert case["final_verdict"] == "violation" and case["final_holding"] == FIRST_HOLDING
    assert case["appeal_verdict"] == "violation" and case["appeal_confidence"] == 81
    assert credit(contract, pet) == FILING_BOND + APPEAL_BOND
    assert credit(contract, resp) == 0
    petitioner = standing_of(contract, founder, pet)
    respondent = standing_of(contract, founder, resp)
    assert petitioner["compensation_wei"] == APPEAL_BOND
    assert respondent["bonds_forfeited_wei"] == APPEAL_BOND and respondent["appeals_lost"] == 1
    assert respondent["strikes"] == 1
    assert contract.get_accounting()["total_locked_bonds"] == 0
    check_books(contract, actors, [(founder, CHARTER_ID)])


def test_a_reversal_replaces_the_ruling_and_refunds_the_appellant(direct_vm, court, actors):
    contract, founder, pet, resp = court
    second = ruling("no_violation", cited=[2], confidence=90, holding="Appellate holding.")
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation", holding=FIRST_HOLDING), second)
    appeal(contract, direct_vm, founder, spec, resp)
    rule_appeal(contract, direct_vm, founder, spec, caller=pet)
    case = case_of(contract, founder, spec)
    assert case["status"] == "final" and case["disposition"] == "reversed"
    assert case["verdict"] == "violation"                  # the first-instance record is preserved
    assert case["final_verdict"] == "no_violation" and case["final_holding"] == "Appellate holding."
    assert case["final_cited_articles"] == [2]
    assert credit(contract, resp) == APPEAL_BOND and credit(contract, pet) == FILING_BOND
    respondent = standing_of(contract, founder, resp)
    assert respondent["strikes"] == 0 and respondent["exonerations"] == 1
    assert respondent["appeals_won"] == 1 and respondent["bonds_forfeited_wei"] == 0
    check_books(contract, actors, [(founder, CHARTER_ID)])


def test_a_reversed_ruling_leaves_the_appeal_holding_as_precedent(direct_vm, court):
    contract, founder, pet, resp = court
    second = ruling("no_violation", cited=[1], holding="Appellate holding.")
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation", holding=FIRST_HOLDING), second)
    appeal(contract, direct_vm, founder, spec, resp)
    rule_appeal(contract, direct_vm, founder, spec)
    found = contract.get_precedents(addr(founder), CHARTER_ID, [1])["precedents"]
    assert [(p["verdict"], p["holding"]) for p in found] == [("no_violation", "Appellate holding.")]


def test_petitioner_reversal_to_violation_adds_a_strike(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("no_violation"), ruling("violation", confidence=95))
    appeal(contract, direct_vm, founder, spec, pet)
    rule_appeal(contract, direct_vm, founder, spec)
    assert case_of(contract, founder, spec)["final_verdict"] == "violation"
    assert standing_of(contract, founder, resp)["strikes"] == 1
    assert standing_of(contract, founder, resp)["exonerations"] == 0
    assert standing_of(contract, founder, pet)["appeals_won"] == 1
    assert credit(contract, pet) == FILING_BOND + APPEAL_BOND


def test_reversal_to_inadmissible_costs_the_petitioner_the_filing_bond(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("no_violation"), ruling("inadmissible", cited=[], confidence=91))
    appeal(contract, direct_vm, founder, spec, pet)
    rule_appeal(contract, direct_vm, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["disposition"] == "reversed" and case["final_verdict"] == "inadmissible"
    assert credit(contract, resp) == FILING_BOND            # compensation for the troubled respondent
    assert credit(contract, pet) == APPEAL_BOND             # appeal bond refunded, filing bond gone
    assert standing_of(contract, founder, pet)["inadmissible_filings"] == 1
    check_books(contract, actors, [(founder, CHARTER_ID)])


@pytest.mark.parametrize("confidence", [80, 85, 89])
def test_a_different_verdict_below_ninety_cannot_reverse(direct_vm, court, confidence):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation"),
                ruling("no_violation", confidence=confidence))
    appeal(contract, direct_vm, founder, spec, resp)
    rule_appeal(contract, direct_vm, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["status"] == "appealed" and case["appeal_reason"] == "reversal_below_threshold"
    assert case["appeal_attempts"] == 1 and case["appeal_confidence"] == confidence
    assert case["appeal_verdict"] == "no_violation"


def test_undecided_and_failed_appeal_rulings_change_nothing(direct_vm, court):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation"), ruling("no_violation", confidence=40))
    appeal(contract, direct_vm, founder, spec, resp)
    rule_appeal(contract, direct_vm, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["status"] == "appealed" and case["appeal_attempts"] == 1 and case["appeal_calls"] == 1
    assert case["appeal_verdict"] == "undecided"
    with direct_vm.expect_revert("cooldown"):
        rule_appeal(contract, direct_vm, founder, spec)
    direct_vm.mock_llm(APPEAL_HEAD + r".*Question: [^\n]*CASE-A\b", "garbage")
    advance(direct_vm, 60)
    rule_appeal(contract, direct_vm, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["appeal_reason"] == "model_unavailable_or_unparsable" and case["appeal_calls"] == 2
    assert case["status"] == "appealed" and case["verdict"] == "violation"


def test_the_appeal_is_blind_to_the_first_ruling(direct_vm, court, prompts):
    contract, founder, pet, resp = court
    first = ruling("violation", holding=FIRST_HOLDING, rationale="FIRSTRATIONALE secret.")
    spec = make(contract, direct_vm, founder, pet, resp, first, ruling("violation"))
    appeal(contract, direct_vm, founder, spec, resp)
    rule_appeal(contract, direct_vm, founder, spec)
    prompt = prompts[-1]
    assert "independent fresh review" in prompt
    assert "FIRSTHOLDING" not in prompt and "FIRSTRATIONALE" not in prompt
    assert "You are not shown the earlier decision" in prompt


def test_appeal_injection_by_the_petitioner_resolves_to_inadmissible(direct_vm, court):
    contract, founder, pet, resp = court
    first = ruling("inadmissible", cited=[], attempt="petitioner")
    spec = make(contract, direct_vm, founder, pet, resp, first, ruling("violation", attempt="petitioner"))
    appeal(contract, direct_vm, founder, spec, pet)
    rule_appeal(contract, direct_vm, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["disposition"] == "affirmed" and case["final_verdict"] == "inadmissible"
    assert standing_of(contract, founder, pet)["abuse_flags"] == 1   # counted once, not twice


# ----------------------------------------------------------------------- budget & access
def test_rule_appeal_access_and_state_checks(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation"), ruling("violation"))
    with direct_vm.expect_revert("not awaiting an appeal ruling"):
        rule_appeal(contract, direct_vm, founder, spec)
    appeal(contract, direct_vm, founder, spec, resp)
    direct_vm.sender = actors[8]
    with direct_vm.expect_revert("Only a party or the founder"):
        contract.rule_appeal(addr(founder), CHARTER_ID, spec.case_id)
    rule_appeal(contract, direct_vm, founder, spec, caller=founder)
    assert case_of(contract, founder, spec)["status"] == "final"
    with direct_vm.expect_revert("not awaiting an appeal ruling"):
        rule_appeal(contract, direct_vm, founder, spec)


def test_exhausted_appeal_budget_falls_back_to_the_first_ruling(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation"), ruling("no_violation", confidence=30))
    appeal(contract, direct_vm, founder, spec, resp)
    for _ in range(3):
        rule_appeal(contract, direct_vm, founder, spec)
        advance(direct_vm, HOUR)
    with direct_vm.expect_revert("budget exhausted"):
        rule_appeal(contract, direct_vm, founder, spec)
    finalize(contract, direct_vm, pet, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["status"] == "final" and case["disposition"] == "appeal_inconclusive"
    assert case["final_verdict"] == "violation"
    assert credit(contract, resp) == APPEAL_BOND         # a technical failure never forfeits the bond
    assert credit(contract, pet) == FILING_BOND
    respondent = standing_of(contract, founder, resp)
    assert respondent["appeals_won"] == 0 and respondent["appeals_lost"] == 0 and respondent["strikes"] == 1
    check_books(contract, actors, [(founder, CHARTER_ID)])


def test_an_unresolved_appeal_lapses_at_its_deadline(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation"), None)
    appeal(contract, direct_vm, founder, spec, resp)
    with direct_vm.expect_revert("still open for a ruling"):
        finalize(contract, direct_vm, pet, founder, spec)
    deadline = case_of(contract, founder, spec)["appeal_rule_by"]
    direct_vm.warp(at(deadline - 1))
    with direct_vm.expect_revert("still open for a ruling"):
        finalize(contract, direct_vm, pet, founder, spec)
    direct_vm.warp(at(deadline))
    with direct_vm.expect_revert("Appeal ruling window has closed"):
        rule_appeal(contract, direct_vm, founder, spec)
    finalize(contract, direct_vm, resp, founder, spec)
    assert case_of(contract, founder, spec)["disposition"] == "appeal_inconclusive"
    assert credit(contract, resp) == APPEAL_BOND
    check_books(contract, actors, [(founder, CHARTER_ID)])


def test_the_appeal_never_changes_the_first_instance_record(direct_vm, court):
    contract, founder, pet, resp = court
    spec = make(contract, direct_vm, founder, pet, resp, ruling("violation", cited=[1], holding="H1"),
                ruling("no_violation", cited=[3], confidence=99, holding="H2"))
    before = case_of(contract, founder, spec)
    appeal(contract, direct_vm, founder, spec, resp)
    rule_appeal(contract, direct_vm, founder, spec)
    after = case_of(contract, founder, spec)
    for key in ("verdict", "confidence", "cited_articles", "holding", "rationale", "ruled_at", "appeal_by"):
        assert before[key] == after[key], key
