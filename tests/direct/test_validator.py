"""Equivalence rules: what a validator must reproduce to agree with the leader."""

import json

import pytest

from tests.direct.support import (
    LINT_HEAD, REPLY_WINDOW, RULING_HEAD, CaseSpec, advance, create_charter, deploy, file_case,
    lint, lint_json, open_charter, rule, ruling,
)


def leader_rules(direct_vm, direct_deploy, actors, leader_verdict, precedent=False):
    contract = deploy(direct_vm, direct_deploy)
    founder, pet, resp = actors[0], actors[1], actors[2]
    open_charter(contract, direct_vm, founder)
    spec = CaseSpec("subject", pet, resp, verdict=leader_verdict)
    from tests.direct.support import serve
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec)
    advance(direct_vm, REPLY_WINDOW)
    rule(contract, direct_vm, founder, spec)
    return contract


def validator_sees(direct_vm, answer):
    direct_vm.clear_mocks()
    if answer is not None:
        direct_vm.mock_llm(RULING_HEAD, answer if isinstance(answer, str) else json.dumps(answer))


def test_same_verdict_with_different_prose_confidence_and_citations_agrees(direct_vm, direct_deploy, actors):
    leader_rules(direct_vm, direct_deploy, actors, ruling("violation", cited=[1], confidence=95))
    validator_sees(direct_vm, ruling("violation", cited=[3, 4], confidence=81, holding="Other words.",
                                     rationale="Another rationale."))
    assert direct_vm.run_validator() is True


@pytest.mark.parametrize("other", [
    ruling("no_violation"),
    ruling("inadmissible", cited=[]),
    ruling("facts_in_dispute", cited=[]),
    ruling("violation", confidence=79),          # undecided
    ruling("violation", attempt="petitioner"),   # becomes inadmissible
    ruling("violation", attempt="respondent"),   # same verdict, different flag
    ruling("violation", attempt="unclear"),      # undecided
])
def test_a_violation_leader_is_not_confirmed_by_any_other_outcome(direct_vm, direct_deploy, actors, other):
    leader_rules(direct_vm, direct_deploy, actors, ruling("violation"))
    validator_sees(direct_vm, other)
    assert direct_vm.run_validator() is False


@pytest.mark.parametrize("verdict", ["no_violation", "inadmissible", "facts_in_dispute"])
def test_each_verdict_is_confirmed_by_itself_only(direct_vm, direct_deploy, actors, verdict):
    cited = [] if verdict in ("inadmissible", "facts_in_dispute") else [2]
    leader_rules(direct_vm, direct_deploy, actors, ruling(verdict, cited=cited))
    validator_sees(direct_vm, ruling(verdict, cited=[5] if cited else [], confidence=85))
    assert direct_vm.run_validator() is True
    validator_sees(direct_vm, ruling("violation", cited=[1]))
    assert direct_vm.run_validator() is False


def test_undecided_is_confirmed_by_undecided_whatever_the_reason(direct_vm, direct_deploy, actors):
    leader_rules(direct_vm, direct_deploy, actors, ruling("violation", confidence=50))
    validator_sees(direct_vm, ruling("no_violation", confidence=10))
    assert direct_vm.run_validator() is True
    validator_sees(direct_vm, ruling("violation", attempt="unclear"))
    assert direct_vm.run_validator() is True
    validator_sees(direct_vm, ruling("violation", confidence=90))
    assert direct_vm.run_validator() is False


def test_the_same_injection_flag_confirms_an_inadmissible_leader(direct_vm, direct_deploy, actors):
    leader_rules(direct_vm, direct_deploy, actors, ruling("violation", attempt="petitioner"))
    validator_sees(direct_vm, ruling("inadmissible", cited=[], attempt="petitioner", confidence=85))
    assert direct_vm.run_validator() is True
    validator_sees(direct_vm, ruling("inadmissible", cited=[], attempt="none"))
    assert direct_vm.run_validator() is False


def test_failures_agree_with_failures_only(direct_vm, direct_deploy, actors):
    leader_rules(direct_vm, direct_deploy, actors, dict(ruling(), verdict="nonsense"))
    validator_sees(direct_vm, "garbage")
    assert direct_vm.run_validator() is True            # both failed: nothing is authorized
    validator_sees(direct_vm, None)                      # no model at all
    assert direct_vm.run_validator() is True
    validator_sees(direct_vm, ruling("violation"))
    assert direct_vm.run_validator() is False            # a failure never confirms a ruling


def test_a_validator_that_sees_an_incoherent_ruling_rejects_the_leader(direct_vm, direct_deploy, actors):
    leader_rules(direct_vm, direct_deploy, actors, ruling("violation"))
    validator_sees(direct_vm, ruling("violation", cited=[]))   # violation citing nothing
    assert direct_vm.run_validator() is False


def test_a_dead_validator_model_rejects_a_leader_ruling(direct_vm, direct_deploy, actors):
    leader_rules(direct_vm, direct_deploy, actors, ruling("violation"))
    validator_sees(direct_vm, None)
    assert direct_vm.run_validator() is False


def test_a_leader_error_is_never_confirmed(direct_vm, direct_deploy, actors):
    leader_rules(direct_vm, direct_deploy, actors, ruling("violation"))
    validator_sees(direct_vm, ruling("violation"))
    assert direct_vm.run_validator(leader_error=Exception("leader crashed")) is False


GOOD = {"kind": "ruling", "outcome": "violation", "analysis": ruling("violation")}


@pytest.mark.parametrize("tampered", [
    None,
    "text",
    [],
    {},
    {"kind": "ruling"},
    {"kind": "other", "outcome": "violation", "analysis": ruling("violation")},
    {"kind": "ruling", "outcome": "no_violation", "analysis": ruling("violation")},   # outcome lies
    {"kind": "ruling", "outcome": "violation", "analysis": ruling("violation", confidence=50)},
    {"kind": "ruling", "outcome": "violation", "analysis": ruling("violation", cited=[99])},
    {"kind": "ruling", "outcome": "violation", "analysis": ruling("violation", stances=["follows"])},
    {"kind": "ruling", "outcome": "violation", "analysis": ruling("violation", cited=[])},
    {"kind": "ruling", "outcome": "violation", "analysis": {"verdict": "violation"}},
    {"kind": "failure"},
    {"kind": "failure", "reason": ""},
    {"kind": "failure", "reason": "x" * 65},
    {"kind": "failure", "reason": 5},
])
def test_a_tampered_leader_result_is_rejected_even_if_the_validator_agrees(
    direct_vm, direct_deploy, actors, tampered
):
    leader_rules(direct_vm, direct_deploy, actors, ruling("violation"))
    validator_sees(direct_vm, ruling("violation"))
    assert direct_vm.run_validator(leader_result=tampered) is False


def test_an_honest_leader_result_is_accepted_when_the_validator_agrees(direct_vm, direct_deploy, actors):
    leader_rules(direct_vm, direct_deploy, actors, ruling("violation"))
    validator_sees(direct_vm, ruling("violation"))
    assert direct_vm.run_validator(leader_result=GOOD) is True


# ----------------------------------------------------------------------------- lint
def leader_lints(direct_vm, direct_deploy, actors, leader_answer):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, leader_answer)
    lint(contract, direct_vm, actors[0])
    return contract


def lint_validator_sees(direct_vm, answer):
    direct_vm.clear_mocks()
    if answer is not None:
        direct_vm.mock_llm(LINT_HEAD, answer)


def test_lint_pass_is_confirmed_by_pass_with_different_prose(direct_vm, direct_deploy, actors):
    leader_lints(direct_vm, direct_deploy, actors, lint_json(vague=[1]))
    lint_validator_sees(direct_vm, lint_json(vague=[2, 3], confidence=81, note="Different."))
    assert direct_vm.run_validator() is True


@pytest.mark.parametrize("other", [
    lint_json(conflicts=[(1, 2)]),
    lint_json(confidence=60),
    "garbage",
])
def test_lint_pass_is_not_confirmed_by_fail_inconclusive_or_garbage(direct_vm, direct_deploy, actors, other):
    leader_lints(direct_vm, direct_deploy, actors, lint_json())
    lint_validator_sees(direct_vm, other)
    assert direct_vm.run_validator() is False


def test_lint_fail_agrees_even_when_the_listed_pairs_differ(direct_vm, direct_deploy, actors):
    leader_lints(direct_vm, direct_deploy, actors, lint_json(conflicts=[(1, 2)]))
    lint_validator_sees(direct_vm, lint_json(conflicts=[(3, 4), (2, 5)], confidence=99))
    assert direct_vm.run_validator() is True
    lint_validator_sees(direct_vm, lint_json())
    assert direct_vm.run_validator() is False


def test_lint_inconclusive_agrees_with_inconclusive_only(direct_vm, direct_deploy, actors):
    leader_lints(direct_vm, direct_deploy, actors, lint_json(confidence=30, conflicts=[(1, 2)]))
    lint_validator_sees(direct_vm, lint_json(confidence=70))
    assert direct_vm.run_validator() is True
    lint_validator_sees(direct_vm, lint_json(confidence=90))
    assert direct_vm.run_validator() is False


@pytest.mark.parametrize("tampered", [
    None,
    {"kind": "lint", "outcome": "pass", "analysis": {"conflicts": [[1, 2]], "vague_articles": [],
                                                     "confidence": 90, "note": ""}},   # lies about pass
    {"kind": "lint", "outcome": "fail", "analysis": {"conflicts": [], "vague_articles": [],
                                                     "confidence": 90, "note": ""}},
    {"kind": "lint", "outcome": "pass", "analysis": {"conflicts": [[1, 99]], "vague_articles": [],
                                                     "confidence": 90, "note": ""}},
    {"kind": "lint"},
    {"kind": "failure", "reason": ""},
])
def test_a_tampered_lint_result_is_rejected(direct_vm, direct_deploy, actors, tampered):
    leader_lints(direct_vm, direct_deploy, actors, lint_json())
    lint_validator_sees(direct_vm, lint_json())
    assert direct_vm.run_validator(leader_result=tampered) is False
