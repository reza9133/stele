"""Charter creation, validation and the AI lint gate that opens a charter for cases."""

import pytest

from tests.direct.support import (
    ARTICLES, CHARTER_ID, LINT_HEAD, NOW_TS, addr, at, charter_of, create_charter, deploy,
    lint, lint_json, open_charter, CaseSpec, file_case, MIN_BOND, HOUR,
)

DAY14 = 14 * 24 * 3600


def test_a_new_charter_is_a_draft_with_its_terms_stored(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    key = create_charter(contract, direct_vm, actors[0])
    assert key == addr(actors[0]) + ":" + CHARTER_ID
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "draft"
    assert charter["articles"] == ARTICLES
    assert charter["article_count"] == len(ARTICLES)
    assert charter["founder"].lower() == addr(actors[0])
    assert (charter["probation_strikes"], charter["suspension_strikes"]) == (2, 3)
    assert charter["case_count"] == 0 and charter["precedent_count"] == 0


@pytest.mark.parametrize("bad_id", ["", " ", "-lead", "has space", "slash/inside", "x" * 49, "ünï"])
def test_invalid_charter_ids_revert(direct_vm, direct_deploy, actors, bad_id):
    contract = deploy(direct_vm, direct_deploy)
    with direct_vm.expect_revert("Invalid charter id"):
        create_charter(contract, direct_vm, actors[0], bad_id)


@pytest.mark.parametrize("field,value,message", [
    ("title", "", "Invalid title"),
    ("title", "t" * 101, "Invalid title"),
    ("preamble", "", "Invalid preamble"),
    ("preamble", "p" * 501, "Invalid preamble"),
    ("filing_bond", MIN_BOND - 1, "Bond below minimum"),
    ("appeal_bond", MIN_BOND - 1, "Bond below minimum"),
    ("reply_window", 119, "Invalid reply window"),
    ("reply_window", DAY14 + 1, "Invalid reply window"),
    ("appeal_window", 119, "Invalid appeal window"),
    ("appeal_window", DAY14 + 1, "Invalid appeal window"),
    ("probation", 0, "Invalid strike thresholds"),
    ("probation", 4, "Invalid strike thresholds"),
    ("suspension", 11, "Invalid strike thresholds"),
])
def test_invalid_terms_revert(direct_vm, direct_deploy, actors, field, value, message):
    contract = deploy(direct_vm, direct_deploy)
    with direct_vm.expect_revert(message):
        create_charter(contract, direct_vm, actors[0], **{field: value})


@pytest.mark.parametrize("articles", [
    ARTICLES[:2],
    ARTICLES * 3,
    [*ARTICLES[:3], ""],
    [*ARTICLES[:3], "   "],
    [*ARTICLES[:3], "a" * 401],
])
def test_invalid_article_sets_revert(direct_vm, direct_deploy, actors, articles):
    contract = deploy(direct_vm, direct_deploy)
    with direct_vm.expect_revert():
        create_charter(contract, direct_vm, actors[0], articles=articles)


def test_boundary_terms_are_accepted(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0], articles=["a" * 400] * 12,
                   title="t" * 100, preamble="p" * 500, filing_bond=MIN_BOND,
                   appeal_bond=MIN_BOND, reply_window=120, appeal_window=DAY14,
                   probation=10, suspension=10)
    assert charter_of(contract, actors[0])["article_count"] == 12
    create_charter(contract, direct_vm, actors[0], "min", articles=ARTICLES[:3],
                   probation=1, suspension=1)


def test_duplicate_ids_revert_per_founder_but_not_across_founders(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    with direct_vm.expect_revert("Duplicate charter id"):
        create_charter(contract, direct_vm, actors[0])
    create_charter(contract, direct_vm, actors[1])
    assert contract.get_charter_count() == 2


def test_whitespace_in_text_is_collapsed(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0], title="  Spaced \n  title ",
                   articles=["one   two", "b b", "c\tc"])
    charter = charter_of(contract, actors[0])
    assert charter["title"] == "Spaced title"
    assert charter["articles"] == ["one two", "b b", "c c"]


def test_unknown_charter_reverts(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    with direct_vm.expect_revert("Charter not found"):
        contract.get_charter(addr(actors[0]), "nope")


# ------------------------------------------------------------------------------- lint
def test_a_consistent_charter_passes_lint_and_opens(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    open_charter(contract, direct_vm, actors[0])
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "active"
    assert charter["activated_at"] == NOW_TS
    assert charter["lint_calls"] == 1 and charter["lint_attempts"] == 1
    assert charter["lint_conflicts"] == "" and charter["lint_confidence"] == 92


def test_a_contradictory_charter_is_rejected_for_good(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, lint_json(conflicts=[(3, 1), (2, 5)], vague=[4], note="A3 vs A1."))
    lint(contract, direct_vm, actors[0])
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "rejected"
    assert charter["lint_conflicts"] == "1-3,2-5"
    assert charter["lint_vague_articles"] == "4"
    assert charter["lint_reason"] == "conflicting_articles"
    direct_vm.warp(at(NOW_TS + DAY14))
    with direct_vm.expect_revert("not awaiting review"):
        lint(contract, direct_vm, actors[0])


def test_vague_articles_alone_do_not_block_a_charter(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, lint_json(vague=[2, 4]))
    lint(contract, direct_vm, actors[0])
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "active" and charter["lint_vague_articles"] == "2,4"


def test_only_the_founder_can_lint(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, lint_json())
    with direct_vm.expect_revert("Charter not found"):
        lint(contract, direct_vm, actors[1])
    assert charter_of(contract, actors[0])["status"] == "draft"


def test_an_active_charter_cannot_be_linted_again(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    open_charter(contract, direct_vm, actors[0])
    direct_vm.warp(at(NOW_TS + HOUR))
    with direct_vm.expect_revert("not awaiting review"):
        lint(contract, direct_vm, actors[0])


@pytest.mark.parametrize("confidence", [0, 50, 79])
def test_low_confidence_lint_is_inconclusive_and_retryable(direct_vm, direct_deploy, actors, confidence):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, lint_json(confidence=confidence))
    lint(contract, direct_vm, actors[0])
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "draft" and charter["lint_attempts"] == 1
    direct_vm.mock_llm(LINT_HEAD, lint_json(confidence=80))
    direct_vm.warp(at(NOW_TS + 61))
    lint(contract, direct_vm, actors[0])
    assert charter_of(contract, actors[0])["status"] == "active"


def test_low_confidence_conflicts_do_not_reject(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, lint_json(conflicts=[(1, 2)], confidence=79))
    lint(contract, direct_vm, actors[0])
    assert charter_of(contract, actors[0])["status"] == "draft"


def test_lint_cooldown_blocks_an_immediate_retry(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, lint_json(confidence=10))
    lint(contract, direct_vm, actors[0])
    with direct_vm.expect_revert("cooldown"):
        lint(contract, direct_vm, actors[0])
    direct_vm.warp(at(NOW_TS + 60))
    lint(contract, direct_vm, actors[0])


@pytest.mark.parametrize("answer", [
    "not json at all",
    "[]",
    '{"conflicts": [], "vague_articles": [], "confidence": 90}',
    '{"conflicts": [[1, 9]], "vague_articles": [], "confidence": 90, "note": "x"}',
    '{"conflicts": [[2, 2]], "vague_articles": [], "confidence": 90, "note": "x"}',
    '{"conflicts": [[1]], "vague_articles": [], "confidence": 90, "note": "x"}',
    '{"conflicts": [], "vague_articles": [0], "confidence": 90, "note": "x"}',
    '{"conflicts": [], "vague_articles": [], "confidence": "90", "note": "x"}',
    '{"conflicts": [], "vague_articles": [], "confidence": 101, "note": "x"}',
    '{"conflicts": [], "vague_articles": [], "confidence": true, "note": "x"}',
    '{"conflicts": [], "vague_articles": [], "confidence": 90, "note": 5}',
])
def test_malformed_lint_output_never_opens_or_rejects_a_charter(direct_vm, direct_deploy, actors, answer):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, answer)
    lint(contract, direct_vm, actors[0])
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "draft"
    # Text that is not JSON never reaches the contract: the SDK raises while decoding it.
    expected = "model_unavailable_or_unparsable" if answer == "not json at all" else "malformed_model_output"
    assert charter["lint_reason"] == expected
    assert charter["lint_calls"] == 1 and charter["lint_attempts"] == 0


def test_a_model_outage_is_a_retryable_failure(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    lint(contract, direct_vm, actors[0])  # no mock registered at all
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "draft" and charter["lint_reason"] == "model_unavailable_or_unparsable"


def test_lint_tolerates_extra_keys_and_duplicate_pairs(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, '{"conflicts": [[4, 2], [2, 4]], "vague_articles": [3, 3],'
                                  ' "confidence": 95, "note": "dup", "extra": 1}')
    lint(contract, direct_vm, actors[0])
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "rejected" and charter["lint_conflicts"] == "2-4"
    assert charter["lint_vague_articles"] == "3"


def test_lint_budget_exhaustion_rejects_the_charter(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, lint_json(confidence=10))
    moment = NOW_TS
    for _ in range(3):
        direct_vm.warp(at(moment))
        lint(contract, direct_vm, actors[0])
        moment += HOUR
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "rejected" and charter["lint_reason"] == "review_budget_exhausted"
    assert charter["lint_attempts"] == 3


def test_lint_call_budget_counts_failures_too(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    direct_vm.mock_llm(LINT_HEAD, "garbage")
    moment = NOW_TS
    for _ in range(5):
        direct_vm.warp(at(moment))
        lint(contract, direct_vm, actors[0])
        moment += HOUR
    charter = charter_of(contract, actors[0])
    assert charter["status"] == "rejected" and charter["lint_calls"] == 5
    assert charter["lint_reason"] == "review_budget_exhausted"


def test_cases_cannot_be_filed_on_draft_or_rejected_charters(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    create_charter(contract, direct_vm, actors[0])
    spec = CaseSpec("early", actors[1], actors[2])
    with direct_vm.expect_revert("not open for cases"):
        file_case(contract, direct_vm, actors[0], spec)
    direct_vm.mock_llm(LINT_HEAD, lint_json(conflicts=[(1, 2)]))
    lint(contract, direct_vm, actors[0])
    with direct_vm.expect_revert("not open for cases"):
        file_case(contract, direct_vm, actors[0], spec, topup=False)


def test_listing_is_newest_first_and_paged(direct_vm, direct_deploy, actors):
    contract = deploy(direct_vm, direct_deploy)
    for number in range(5):
        create_charter(contract, direct_vm, actors[number % 2], f"c{number}")
    page = contract.list_charters(0, 2)
    assert page["total"] == 5 and page["has_more"] is True
    assert [e["charter_id"] for e in page["entries"]] == ["c4", "c3"]
    page = contract.list_charters(4, 20)
    assert [e["charter_id"] for e in page["entries"]] == ["c0"] and page["has_more"] is False
    assert contract.list_charters(9, 20)["entries"] == []
    assert len(contract.list_charters(0, 1000)["entries"]) == 5  # page size is capped, not an error
