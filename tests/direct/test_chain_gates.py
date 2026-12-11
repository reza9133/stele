"""Gates that protect the Studionet deployment: header, v0.4 constructs, ABI and tooling pins."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "contracts" / "stele.py").read_text()
LINES = SOURCE.splitlines()


def test_the_runner_header_is_the_pinned_v04_one():
    assert LINES[0] == "# v0.4.0"
    assert LINES[1] == '# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }'
    assert "1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" not in SOURCE


@pytest.mark.parametrize("pattern", [
    r"run_nondet_unsafe", r"salt_nonce", r"def __receive__", r"\bgas\s*=",
    r"@gl\.public[^\n]*\n\s*def __\w+__",
])
def test_no_removed_v04_construct_comes_back(pattern):
    assert re.search(pattern, SOURCE) is None


def test_the_contract_uses_run_nondet_and_no_other_nondeterminism():
    assert SOURCE.count("gl.vm.run_nondet(") == 2          # one for lint, one shared by both rulings
    assert "gl.nondet.exec_prompt(" in SOURCE
    assert "gl.nondet.web" not in SOURCE                    # everything the model reads is on chain
    assert "import random" not in SOURCE and "uuid" not in SOURCE


def test_nothing_nondeterministic_runs_outside_the_equivalence_block():
    outside = SOURCE.split("def _observe_ruling")[0]
    assert "exec_prompt" not in outside


def test_the_only_native_transfer_is_the_pull_payment_withdrawal():
    assert SOURCE.count("emit_transfer") == 1
    assert SOURCE.count("_send_gen(") == 2                  # definition + the one call in withdraw_credit
    withdraw = SOURCE.split("def withdraw_credit")[1].split("@gl.public")[0]
    assert "_send_gen(owner" in withdraw and "_spend_credit" in withdraw
    assert withdraw.index("_spend_credit") < withdraw.index("_send_gen(")   # state first, transfer last


def test_every_public_method_is_a_documented_surface():
    names = set(re.findall(r"@gl\.public\.(?:write\.payable|write|view)\n    def (\w+)", SOURCE))
    assert names == {
        "deposit_credit", "withdraw_credit", "get_available_credit", "get_accounting", "create_charter",
        "lint_charter", "file_case", "reply_to_case", "withdraw_case", "rule_case", "appeal_case",
        "rule_appeal", "finalize_case", "get_charter", "get_case", "get_charter_count", "list_charters",
        "list_cases", "get_precedents", "get_standing", "get_info",
    }


def test_the_tracked_abi_artifact_matches_the_contract_surface():
    schema = json.loads((ROOT / "artifacts" / "stele.abi.json").read_text())
    methods = schema["methods"]
    writes = {name for name, item in methods.items() if not item["readonly"]}
    assert writes == {"deposit_credit", "withdraw_credit", "create_charter", "lint_charter", "file_case",
                      "reply_to_case", "withdraw_case", "rule_case", "appeal_case", "rule_appeal",
                      "finalize_case"}
    assert methods["deposit_credit"]["payable"] is True
    assert schema["ctor"]["params"] == []


def test_dependencies_are_pinned_to_the_studionet_tooling():
    pins = (ROOT / "requirements.txt").read_text()
    for pin in ("genlayer-py==0.19.0", "genlayer-test==0.30.0", "genvm-linter==0.11.0"):
        assert pin in pins


def test_the_contract_version_is_semver_and_reported():
    match = re.search(r'^VERSION = "(\d+\.\d+\.\d+)"$', SOURCE, re.M)
    assert match and match.group(1) == "1.0.0"
