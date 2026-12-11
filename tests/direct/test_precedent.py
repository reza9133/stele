"""Precedent memory: deterministic selection, quoting, and the coherence rule."""

import pytest

from tests.direct.support import (
    advance, warp_to, APPEAL_HEAD, APPEAL_WINDOW, CHARTER_ID, NOW_TS, REPLY_WINDOW, RULING_HEAD, CaseSpec, addr, at,
    case_of, deploy, file_case, finalize, open_charter, rule, ruling, serve, settled_case,
)


@pytest.fixture
def court(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    founder, pet, resp = actors[0], actors[1], actors[2]
    open_charter(contract, direct_vm, founder)
    return contract, founder, pet, resp


def precedents(contract, founder, invoked):
    return contract.get_precedents(addr(founder), CHARTER_ID, invoked)["precedents"]


def settle(contract, direct_vm, founder, pet, resp, name, verdict="violation", cited=(1,), invoked=(1,),
           holding=None):
    shown = len(precedents(contract, founder, list(invoked)))
    spec = CaseSpec(name, pet, resp, invoked=invoked,
                    verdict=ruling(verdict, cited=cited, stances=["not_relevant"] * shown,
                                   holding=holding or f"Holding of {name}."))
    settled_case(contract, direct_vm, founder, spec)
    return spec


def test_a_final_merits_ruling_becomes_precedent(direct_vm, court):
    contract, founder, pet, resp = court
    assert precedents(contract, founder, [1]) == []
    settle(contract, direct_vm, founder, pet, resp, "one")
    found = precedents(contract, founder, [1])
    assert [p["case_id"] for p in found] == ["C-one"]
    assert found[0]["verdict"] == "violation" and found[0]["holding"] == "Holding of one."
    assert found[0]["cited"] == [1] and found[0]["number"] == 0
    assert contract.get_charter(addr(founder), CHARTER_ID)["precedent_count"] == 1


def test_a_ruled_but_not_final_case_is_not_precedent_yet(direct_vm, court):
    contract, founder, pet, resp = court
    spec = CaseSpec("one", pet, resp)
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec)
    direct_vm.warp(at(NOW_TS + REPLY_WINDOW))
    rule(contract, direct_vm, founder, spec)
    assert precedents(contract, founder, [1]) == []


@pytest.mark.parametrize("verdict,cited", [("inadmissible", []), ("facts_in_dispute", [1])])
def test_only_merits_rulings_are_precedent(direct_vm, court, verdict, cited):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one", verdict, cited)
    assert precedents(contract, founder, [1]) == []
    assert contract.get_charter(addr(founder), CHARTER_ID)["precedent_count"] == 0


def test_no_violation_is_precedent_too(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one", "no_violation", (2,), (2,))
    assert precedents(contract, founder, [2])[0]["verdict"] == "no_violation"


def test_selection_is_by_article_overlap_with_invoked_or_cited(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "inv", cited=(4,), invoked=(1,))
    settle(contract, direct_vm, founder, pet, resp, "cit", cited=(2,), invoked=(5,))
    assert [p["case_id"] for p in precedents(contract, founder, [1])] == ["C-inv"]
    assert [p["case_id"] for p in precedents(contract, founder, [4])] == ["C-inv"]
    assert [p["case_id"] for p in precedents(contract, founder, [5])] == ["C-cit"]
    assert [p["case_id"] for p in precedents(contract, founder, [2])] == ["C-cit"]
    assert precedents(contract, founder, [3]) == []
    assert {p["case_id"] for p in precedents(contract, founder, [1, 2])} == {"C-inv", "C-cit"}


def test_selection_is_newest_first_and_capped_at_three(direct_vm, court):
    contract, founder, pet, resp = court
    for index in range(5):
        settle(contract, direct_vm, founder, pet, resp, f"p{index}")
        advance(direct_vm, 60)
    found = precedents(contract, founder, [1])
    assert [p["case_id"] for p in found] == ["C-p4", "C-p3", "C-p2"]


def test_the_scan_is_bounded_to_the_newest_sixty_four_precedents(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "old", cited=(1,), invoked=(1,))
    for index in range(64):
        advance(direct_vm, 60)
        settle(contract, direct_vm, founder, pet, resp, f"f{index}", "no_violation", (2,), (2,))
    assert contract.get_charter(addr(founder), CHARTER_ID)["precedent_count"] == 65
    assert precedents(contract, founder, [1]) == []     # "old" fell out of the scan window
    assert len(precedents(contract, founder, [2])) == 3


def test_new_cases_are_shown_the_selected_precedents(direct_vm, court, prompts):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one", holding="Resale of bought produce is banned.")
    advance(direct_vm, 60)
    spec = CaseSpec("two", pet, resp, verdict=ruling(stances=["follows"]))
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec)
    advance(direct_vm, REPLY_WINDOW)
    rule(contract, direct_vm, founder, spec)
    prompt = prompts[-1]
    assert "There are 1 precedents P1..P1" in prompt
    assert "P1 (earlier final ruling, case C-one)" in prompt
    assert "Resale of bought produce is banned." in prompt
    assert "verdict: violation" in prompt
    case = case_of(contract, founder, spec)
    assert case["status"] == "ruled" and case["precedent_ids"] == ["C-one"]
    assert case["precedent_stances"] == ["follows"]


def test_unrelated_cases_are_shown_no_precedent(direct_vm, court, prompts):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one")
    advance(direct_vm, 60)
    spec = CaseSpec("two", pet, resp, invoked=(5,), verdict=ruling(cited=(5,)))
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec)
    advance(direct_vm, REPLY_WINDOW)
    rule(contract, direct_vm, founder, spec)
    assert "no earlier final ruling relates" in prompts[-1]
    assert case_of(contract, founder, spec)["precedent_ids"] == []


# ----------------------------------------------------------------------- coherence
def later_case(contract, direct_vm, founder, pet, resp, verdict_json):
    advance(direct_vm, 60)
    spec = CaseSpec("two", pet, resp, verdict=verdict_json)
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec)
    advance(direct_vm, REPLY_WINDOW)
    rule(contract, direct_vm, founder, spec)
    return spec


def test_following_a_precedent_and_reaching_its_verdict_is_coherent(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one", "violation")
    spec = later_case(contract, direct_vm, founder, pet, resp, ruling("violation", stances=["follows"]))
    assert case_of(contract, founder, spec)["status"] == "ruled"


def test_following_a_precedent_but_reaching_the_opposite_verdict_is_rejected(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one", "violation")
    spec = later_case(contract, direct_vm, founder, pet, resp,
                      ruling("no_violation", cited=(1,), stances=["follows"]))
    case = case_of(contract, founder, spec)
    assert case["status"] == "filed" and case["reason"] == "incoherent_ruling" and case["attempts"] == 0


def test_following_a_precedent_while_dismissing_is_incoherent(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one", "violation")
    spec = later_case(contract, direct_vm, founder, pet, resp, ruling("inadmissible", cited=(), stances=["follows"]))
    assert case_of(contract, founder, spec)["reason"] == "incoherent_ruling"


def test_distinguishing_a_precedent_permits_the_opposite_verdict(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one", "violation")
    spec = later_case(contract, direct_vm, founder, pet, resp,
                      ruling("no_violation", cited=(1,), stances=["distinguishes"]))
    case = case_of(contract, founder, spec)
    assert case["status"] == "ruled" and case["verdict"] == "no_violation"


def test_not_relevant_permits_any_verdict(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one", "no_violation", (1,))
    spec = later_case(contract, direct_vm, founder, pet, resp, ruling("violation", stances=["not_relevant"]))
    assert case_of(contract, founder, spec)["verdict"] == "violation"


def test_stances_must_match_the_number_of_precedents(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one")
    for stances in ([], ["follows", "follows"], ["perhaps"]):
        advance(direct_vm, 60)
        spec = CaseSpec(f"x{len(stances)}{stances[:1] and stances[0][:2] or ''}", pet, resp,
                        verdict=ruling(stances=stances))
        serve(direct_vm, [spec])
        file_case(contract, direct_vm, founder, spec)
        advance(direct_vm, REPLY_WINDOW)
        rule(contract, direct_vm, founder, spec)
        assert case_of(contract, founder, spec)["reason"] == "malformed_model_output"


def test_with_several_precedents_each_follows_claim_is_checked(direct_vm, court):
    contract, founder, pet, resp = court
    settle(contract, direct_vm, founder, pet, resp, "one", "violation")
    advance(direct_vm, 60)
    settle(contract, direct_vm, founder, pet, resp, "two", "no_violation")
    advance(direct_vm, 60)
    # newest first: P1 = two (no_violation), P2 = one (violation). Following both cannot be coherent.
    spec = CaseSpec("three", pet, resp, verdict=ruling("no_violation", stances=["follows", "follows"]))
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec)
    advance(direct_vm, REPLY_WINDOW)
    rule(contract, direct_vm, founder, spec)
    assert case_of(contract, founder, spec)["reason"] == "incoherent_ruling"
    direct_vm.mock_llm(RULING_HEAD + r".*Question: [^\n]*CASE-THREE\b",
                       __import__("json").dumps(ruling("no_violation", stances=["follows", "distinguishes"])))
    advance(direct_vm, 60)
    rule(contract, direct_vm, founder, spec)
    case = case_of(contract, founder, spec)
    assert case["status"] == "ruled" and case["precedent_ids"] == ["C-two", "C-one"]
    assert case["precedent_stances"] == ["follows", "distinguishes"]


def test_the_appeal_sees_the_same_precedents_as_the_first_instance(direct_vm, direct_deploy, actors, prompts):
    from tests.direct.support import appeal, rule_appeal, ruled_case, DAY
    contract = deploy(direct_vm, direct_deploy)
    founder, pet, resp = actors[0], actors[1], actors[2]
    open_charter(contract, direct_vm, founder, appeal_window=3 * DAY)
    settle(contract, direct_vm, founder, pet, resp, "one")
    advance(direct_vm, 60)
    spec = CaseSpec("two", pet, resp, verdict=ruling("violation", stances=["follows"]),
                    appeal_verdict=ruling("violation", stances=["follows"]))
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec)
    advance(direct_vm, REPLY_WINDOW)
    rule(contract, direct_vm, founder, spec)
    # A newer precedent becomes final while case two still waits: an affirmed appeal closes a
    # case immediately, so it needs no appeal window of its own.
    late_ruling = ruling("no_violation", stances=["not_relevant"], holding="A newer rule.")
    late = CaseSpec("late", pet, resp, verdict=late_ruling, appeal_verdict=late_ruling)
    ruled_case(contract, direct_vm, founder, late)
    appeal(contract, direct_vm, founder, late, pet)
    rule_appeal(contract, direct_vm, founder, late, caller=pet)
    assert case_of(contract, founder, late)["status"] == "final"
    assert [p["case_id"] for p in precedents(contract, founder, [1])][0] == "C-late"
    appeal(contract, direct_vm, founder, spec, resp)
    rule_appeal(contract, direct_vm, founder, spec, caller=resp)
    prompt = prompts[-1]
    assert "independent fresh review" in prompt
    assert "case C-one" in prompt and "A newer rule." not in prompt
    assert "There are 1 precedents P1..P1" in prompt
