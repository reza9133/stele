"""Filing, replying and withdrawing a case."""

import pytest

from tests.direct.support import (
    CHARTER_ID, FILING_BOND, HOUR, NOW_TS, REPLY_WINDOW, CaseSpec, addr, at, case_of, check_books,
    credit, deploy, deposit, file_case, finalize, open_charter, reply, rule, serve, standing_of,
)


@pytest.fixture
def court(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    founder, pet, resp = actors[0], actors[1], actors[2]
    open_charter(contract, direct_vm, founder)
    return contract, founder, pet, resp


def test_filing_locks_the_bond_and_records_the_petition(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp, invoked=(3, 1))
    file_case(contract, direct_vm, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["status"] == "filed" and case["number"] == 0
    assert case["invoked_articles"] == [1, 3]
    assert case["petitioner"].lower() == addr(pet) and case["respondent"].lower() == addr(resp)
    assert case["bond_wei"] == FILING_BOND and case["deemed_admitted"] is True
    assert case["reply_by"] == NOW_TS + REPLY_WINDOW and case["rule_by"] == case["reply_by"] + 3 * 86400
    assert credit(contract, pet) == 0
    assert contract.get_accounting()["total_locked_bonds"] == FILING_BOND
    assert standing_of(contract, founder, pet)["cases_filed"] == 1
    assert standing_of(contract, founder, resp)["cases_against"] == 1
    check_books(contract, actors, [(founder, CHARTER_ID)])


def test_filing_needs_enough_credit(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    with direct_vm.expect_revert("Insufficient available credit"):
        file_case(contract, direct_vm, founder, spec, topup=False)
    deposit(contract, direct_vm, pet, FILING_BOND - 1)
    with direct_vm.expect_revert("Insufficient available credit"):
        file_case(contract, direct_vm, founder, spec, topup=False)
    assert contract.get_accounting()["total_locked_bonds"] == 0


def test_respondent_must_differ_and_be_a_real_address(direct_vm, court):
    contract, founder, pet, resp = court
    deposit(contract, direct_vm, pet, FILING_BOND)
    direct_vm.sender = pet
    with direct_vm.expect_revert("must differ"):
        contract.file_case(addr(founder), CHARTER_ID, "x", addr(pet), [1], "q", "f")
    with direct_vm.expect_revert("Zero respondent"):
        contract.file_case(addr(founder), CHARTER_ID, "x", "0x" + "0" * 40, [1], "q", "f")
    with direct_vm.expect_revert("Invalid respondent"):
        contract.file_case(addr(founder), CHARTER_ID, "x", "bob", [1], "q", "f")


@pytest.mark.parametrize("invoked,message", [
    ([], "between 1 and 3"),
    ([1, 2, 3, 4], "between 1 and 3"),
    ([0], "out of range"),
    ([7], "out of range"),
    ([-1], "out of range"),
    ([2, 2], "Duplicate invoked"),
    ([True], "out of range"),
    (["1"], "out of range"),
])
def test_invoked_articles_are_validated(direct_vm, court, invoked, message):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    deposit(contract, direct_vm, pet, FILING_BOND)
    direct_vm.sender = pet
    with direct_vm.expect_revert():
        contract.file_case(addr(founder), CHARTER_ID, spec.case_id, addr(resp), invoked, "q", "f")


@pytest.mark.parametrize("question,facts", [("", "f"), ("q", ""), ("   ", "f"), ("q" * 241, "f"), ("q", "f" * 701)])
def test_question_and_facts_are_bounded(direct_vm, court, question, facts):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    with direct_vm.expect_revert("Invalid"):
        file_case(contract, direct_vm, founder, spec, question=question, facts=facts)


def test_boundary_lengths_are_accepted(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec, question="q" * 240, facts="f" * 700)
    assert len(case_of(contract, founder, spec)["facts"]) == 700


@pytest.mark.parametrize("bad", ["", "-x", "a b", "a/b", "y" * 49])
def test_case_ids_are_validated(direct_vm, court, bad):
    contract, founder, pet, resp = court
    deposit(contract, direct_vm, pet, FILING_BOND)
    direct_vm.sender = pet
    with direct_vm.expect_revert("Invalid case id"):
        contract.file_case(addr(founder), CHARTER_ID, bad, addr(resp), [1], "q", "f")


def test_duplicate_case_ids_revert_even_from_other_petitioners(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    with direct_vm.expect_revert("Duplicate case id"):
        file_case(contract, direct_vm, founder, spec)
    other = CaseSpec("a", actors[3], resp)
    with direct_vm.expect_revert("Duplicate case id"):
        file_case(contract, direct_vm, founder, other)


def test_the_same_case_id_can_live_in_two_charters(direct_vm, court, actors):
    contract, founder, pet, resp = court
    open_charter(contract, direct_vm, actors[5], "other")
    one = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, one)
    file_case(contract, direct_vm, actors[5], one, charter_id="other")
    assert contract.get_charter(addr(founder), CHARTER_ID)["case_count"] == 1
    assert contract.get_charter(addr(actors[5]), "other")["case_count"] == 1


def test_case_numbers_follow_filing_order(direct_vm, court):
    contract, founder, pet, resp = court
    specs = [CaseSpec(f"n{i}", pet, resp) for i in range(3)]
    for spec in specs:
        file_case(contract, direct_vm, founder, spec)
    assert [case_of(contract, founder, s)["number"] for s in specs] == [0, 1, 2]
    listing = contract.list_cases(addr(founder), CHARTER_ID, 0, 20)
    assert [e["case_id"] for e in listing["entries"]] == ["C-n2", "C-n1", "C-n0"]


# ------------------------------------------------------------------------------ reply
def test_only_the_respondent_can_reply(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    for outsider in (pet, founder, actors[4]):
        direct_vm.sender = outsider
        with direct_vm.expect_revert("Only the respondent"):
            contract.reply_to_case(addr(founder), CHARTER_ID, spec.case_id, "admit", "hi")


def test_a_reply_is_recorded_once(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    reply(contract, direct_vm, founder, spec, stance=" Admit ", text="  I did   it. ")
    case = case_of(contract, founder, spec)
    assert case["reply_stance"] == "admit" and case["reply_text"] == "I did it."
    assert case["deemed_admitted"] is False
    assert standing_of(contract, founder, resp)["replies_filed"] == 1
    with direct_vm.expect_revert("already filed"):
        reply(contract, direct_vm, founder, spec)


@pytest.mark.parametrize("stance", ["", "maybe", "deny", "ADMITT"])
def test_stance_must_be_admit_or_dispute(direct_vm, court, stance):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    with direct_vm.expect_revert("Invalid stance"):
        reply(contract, direct_vm, founder, spec, stance=stance)


@pytest.mark.parametrize("text", ["", "   ", "r" * 501])
def test_reply_text_is_bounded(direct_vm, court, text):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    with direct_vm.expect_revert("Invalid reply"):
        reply(contract, direct_vm, founder, spec, text=text)


def test_reply_window_boundary(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    direct_vm.warp(at(NOW_TS + REPLY_WINDOW - 1))
    reply(contract, direct_vm, founder, spec, stance="dispute")
    assert case_of(contract, founder, spec)["reply_stance"] == "dispute"
    late = CaseSpec("b", pet, resp)
    direct_vm.warp(at(NOW_TS))
    file_case(contract, direct_vm, founder, late)
    direct_vm.warp(at(NOW_TS + REPLY_WINDOW))
    with direct_vm.expect_revert("Reply window is closed"):
        reply(contract, direct_vm, founder, late)


def test_no_reply_after_the_case_is_ruled(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec)
    direct_vm.warp(at(NOW_TS + REPLY_WINDOW + 1))
    rule(contract, direct_vm, founder, spec)
    with direct_vm.expect_revert("Reply window is closed"):
        reply(contract, direct_vm, founder, spec)


# --------------------------------------------------------------------------- withdraw
def test_petitioner_can_withdraw_before_any_ruling_attempt(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    direct_vm.sender = pet
    contract.withdraw_case(addr(founder), CHARTER_ID, spec.case_id)
    case = case_of(contract, founder, spec)
    assert case["status"] == "withdrawn" and case["disposition"] == "withdrawn"
    assert credit(contract, pet) == FILING_BOND
    assert contract.get_accounting()["total_locked_bonds"] == 0
    check_books(contract, actors, [(founder, CHARTER_ID)])
    with direct_vm.expect_revert("no longer be withdrawn"):
        contract.withdraw_case(addr(founder), CHARTER_ID, spec.case_id)


def test_only_the_petitioner_can_withdraw(direct_vm, court, actors):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    for outsider in (resp, founder, actors[4]):
        direct_vm.sender = outsider
        with direct_vm.expect_revert("Only the petitioner"):
            contract.withdraw_case(addr(founder), CHARTER_ID, spec.case_id)


def test_a_failed_ruling_attempt_locks_in_the_case(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    file_case(contract, direct_vm, founder, spec)
    direct_vm.warp(at(NOW_TS + REPLY_WINDOW))
    rule(contract, direct_vm, founder, spec)  # no mock: a model failure that still counts
    assert case_of(contract, founder, spec)["review_calls"] == 1
    direct_vm.sender = pet
    with direct_vm.expect_revert("no longer be withdrawn"):
        contract.withdraw_case(addr(founder), CHARTER_ID, spec.case_id)


def test_a_withdrawn_case_cannot_be_replied_ruled_or_finalized(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("a", pet, resp)
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec)
    direct_vm.sender = pet
    contract.withdraw_case(addr(founder), CHARTER_ID, spec.case_id)
    direct_vm.warp(at(NOW_TS + 10 * 86400))
    with direct_vm.expect_revert():
        reply(contract, direct_vm, founder, spec)
    with direct_vm.expect_revert("not awaiting a ruling"):
        rule(contract, direct_vm, founder, spec)
    with direct_vm.expect_revert("already closed"):
        finalize(contract, direct_vm, pet, founder, spec)
