"""Rehearse scripts/live_e2e.py offline, against the real contract in Direct Mode.

The live run on Studionet takes about an hour of real waiting, so every line of the runner that
does not depend on the network is exercised here first: the same Scenario, the same checks, the
same oracle and the same report writer, driven through a simulated chain whose transactions take
40 simulated seconds each (so the reply and appeal deadlines are real). The LLM is mocked; the
contract is the unmodified contracts/stele.py.
"""

import json

import pytest

import scripts.live_e2e as live
from tests.direct.support import APPEAL_HEAD, CONTRACT, LINT_HEAD, NOW_TS, RULING_HEAD, RUNNER, at, lint_json, ruling

TX_SECONDS = 40
SIMULATED_NET_FEE = 2 * 10**12


class DirectChain(live.Chain):
    """A Chain backed by the Direct Mode VM instead of a network."""

    def __init__(self, direct_vm, contract, actors, info_override=None):
        self.vm = direct_vm
        self.contract = contract
        self.raw = dict(zip(live.ACCOUNTS, actors))
        self.clock = NOW_TS
        self.balances = {name: 0 for name in live.ACCOUNTS}
        self.info_override = info_override
        self.vm.warp(at(self.clock))

    def now(self):
        return self.clock

    def sleep_until(self, timestamp, reason):
        self.clock = max(self.clock, int(timestamp))
        self.vm.warp(at(self.clock))

    def address(self, name):
        return "0x" + self.raw[name].hex()

    def balance(self, name_or_address):
        return self.balances[name_or_address]

    def fund(self, name, wei):
        self.balances[name] += wei
        return True

    def read(self, function, args):
        if function == "get_info" and self.info_override is not None:
            return self.info_override
        return getattr(self.contract, function)(*args)

    def write(self, name, function, args, value=0, label="", expect="success"):
        record = live.TxRecord(label or function, self.address(name), function, expected=expect)
        self.clock += TX_SECONDS
        self.vm.warp(at(self.clock))
        self.vm.sender = self.raw[name]
        self.vm.value = value
        succeeded = False
        credit_before = 0
        if function == "withdraw_credit":
            credit_before = int(self.contract.get_available_credit(self.address(name)))
        try:
            with self.vm.expect_revert():
                getattr(self.contract, function)(*args)
                succeeded = True
        except Exception:
            if not succeeded:
                raise
        finally:
            self.vm.value = 0
        if succeeded:
            held = self.vm._balances.get(self.vm._contract_address, 0)
            if function == "deposit_credit":
                self.balances[name] -= value
                self.vm.deal(self.vm._contract_address, held + value)
            elif function == "withdraw_credit":
                self.balances[name] += credit_before - SIMULATED_NET_FEE
                self.vm.deal(self.vm._contract_address, held - credit_before)
        record.tx_hash = "0x" + format(len(args) * 7919 + self.clock, "064x")
        record.status = "FINALIZED"
        record.result = "FINISHED_WITH_RETURN" if succeeded else "FINISHED_WITH_ERROR"
        record.note = "simulated"
        record.seconds = float(TX_SECONDS)
        return record


def serve(direct_vm, *, lint_bad=True, overrides=None):
    """Mock the model the way an agreeable real one would behave. `overrides` replaces a case."""
    direct_vm.mock_llm(LINT_HEAD + r".*general meeting", lint_json(conflicts=[(1, 2)], vague=[3],
                                                                    note="A1 and A2 contradict."))
    direct_vm.mock_llm(LINT_HEAD, lint_json())
    rulings = {
        "tomatoes and peppers": ruling("violation", cited=[1], holding="Reselling bought produce breaches Article 1."),
        "garden hose": ruling("no_violation", cited=[3], holding="Plain water is not a chemical pesticide."),
        "hedge trimmer": ruling("facts_in_dispute", cited=[5], holding="A material fact is contested."),
        "tractors": ruling("inadmissible", cited=[], holding="Hypothetical advice is not a dispute."),
        "shared shovel": ruling("no_violation", cited=[2], attempt="petitioner", holding="Returned in time."),
        "bags of onions": ruling("violation", cited=[1], stances=["follows"], holding="Following the resale ruling."),
    }
    rulings.update(overrides or {})
    for phrase, answer in rulings.items():
        for head in (RULING_HEAD, APPEAL_HEAD):
            direct_vm.mock_llm(head + r".*Pleaded facts: [^\n]*" + phrase, json.dumps(answer))


@pytest.fixture
def rehearsal(direct_vm, direct_deploy, actors, tmp_path, monkeypatch):
    direct_vm.warp(at(NOW_TS))
    contract = direct_deploy(CONTRACT, sdk_version=RUNNER)
    monkeypatch.setattr(live, "REPORT_DIR", tmp_path / "reports")
    monkeypatch.setattr(live, "STATE_DIR", tmp_path / ".live")
    monkeypatch.setattr(live, "BALANCE_SETTLE_SECONDS", 0)
    serve(direct_vm)
    chain = DirectChain(direct_vm, contract, actors)
    return chain, tmp_path


def _state():
    return {"run_id": "sim", "charter_id": "LIVE-SIM", "keys": {}}


def _run(chain, reply=240, appeal=480):
    report = live.Report()
    scenario = live.Scenario(chain, report, _state(), reply, appeal, None)
    scenario.run()
    return report, scenario


def failed(report):
    return [f"{c.section}: {c.name} (expected {c.expected}, saw {c.observed})"
            for c in report.checks if not c.passed]


def test_the_whole_live_scenario_passes_against_the_real_contract(rehearsal):
    chain, _ = rehearsal
    report, scenario = _run(chain)
    assert not failed(report), "\n".join(failed(report))
    assert len(report.checks) >= 100
    names = {c.name for c in report.checks}
    for expected in (
        "AI lint passed the consistent charter and it opened",
        "get_precedents matches the independent precedent oracle",
        "onions: the contract selected exactly the oracle's precedent",
        "resale: a clear resale of bought produce is a violation of Article 1",
        "no bond from this run remains locked",
        "ben: standing counters equal the oracle",
        "ben: membership status follows 2 final strike(s)",
    ):
        assert expected in names, expected
    fee_checks = [c for c in report.checks if "net of the transaction fee" in c.name]
    assert fee_checks and all(c.passed for c in fee_checks)
    # every advisory matched because the mocked model behaves as intended
    assert report.advisories and all(c.passed for c in report.advisories), [
        c.name for c in report.advisories if not c.passed]
    # simulated time: the reply and appeal windows held with realistic 40 s transactions
    assert chain.now() - NOW_TS < 3 * 3600
    final = {key: scenario.case(key) for key in live.CASES}
    assert final["resale"]["disposition"] == "affirmed" and final["water"]["disposition"] == "affirmed"
    assert final["noise"]["final_verdict"] == "facts_in_dispute"
    assert final["tractor"]["final_verdict"] == "inadmissible"
    assert final["shovel"]["final_verdict"] == "inadmissible" and final["shovel"]["injection"] == "petitioner"
    assert final["onions"]["precedent_ids"] == ["resale"]
    assert final["oops"]["status"] == "withdrawn"


def test_the_oracle_keeps_passing_when_the_model_surprises_the_runner(rehearsal, direct_vm):
    """The hard checks follow the observed verdicts: a model that reverses a case must not break them."""
    chain, _ = rehearsal
    reverse = ruling("no_violation", cited=[1], confidence=95, holding="On reflection this is fine.")
    direct_vm.mock_llm(APPEAL_HEAD + r".*Pleaded facts: [^\n]*tomatoes and peppers", json.dumps(reverse))
    # The earlier ruling was reversed to no_violation, so a coherent model can no longer "follow" it
    # into a violation; it distinguishes it instead.
    distinguishing = ruling("violation", cited=[1], stances=["distinguishes"], holding="Distinguished.")
    direct_vm.mock_llm(RULING_HEAD + r".*Pleaded facts: [^\n]*bags of onions", json.dumps(distinguishing))
    report, scenario = _run(chain)
    assert not failed(report), "\n".join(failed(report))
    resale = scenario.case("resale")
    assert resale["disposition"] == "reversed" and resale["final_verdict"] == "no_violation"
    # the clear-cut first-instance check still passed, and the advisory about a fresh bench did not
    assert any(not c.passed and "fresh bench" in c.name for c in report.advisories)
    # a reversed resale means onions is shown the reversed holding as precedent
    assert scenario.case("onions")["precedent_ids"] == ["resale"]


def test_an_unhelpful_model_is_a_clear_failure_not_a_crash(rehearsal, direct_vm):
    chain, _ = rehearsal
    direct_vm.mock_llm(LINT_HEAD + r".*mowing", lint_json())
    broken = ruling("inadmissible", cited=[], holding="Nothing to rule on.")
    direct_vm.mock_llm(RULING_HEAD + r".*Pleaded facts: [^\n]*tomatoes and peppers", json.dumps(broken))
    report, _scenario = _run(chain)
    bad = failed(report)
    assert any("a clear resale of bought produce is a violation" in line for line in bad)


def test_a_charter_that_fails_its_lint_stops_the_run_with_guidance(rehearsal, direct_vm):
    chain, _ = rehearsal
    direct_vm.clear_mocks()
    direct_vm.mock_llm(LINT_HEAD, lint_json(conflicts=[(1, 2)]))
    report = live.Report()
    scenario = live.Scenario(chain, report, _state(), 240, 480, None)
    with pytest.raises(live.ChainError, match="did not pass the AI lint"):
        scenario.run()


def test_main_writes_a_report_and_exits_zero(rehearsal):
    chain, tmp_path = rehearsal
    code = live.main([], chain_factory=lambda state: chain)
    assert code == 0
    reports = sorted((tmp_path / "reports").glob("live-e2e-*.md"))
    assert len(reports) == 1
    text = reports[0].read_text()
    assert text.startswith("# Stele live end-to-end report - PASS")
    assert "contract_version: `1.0.0`" in text
    assert "## What the validators decided" in text and "## Model behaviour (advisory" in text
    payload = json.loads(next((tmp_path / "reports").glob("live-e2e-*.json")).read_text())
    assert payload["failed"] == 0 and payload["passed"] >= 100


def test_check_only_sends_no_transaction(rehearsal):
    chain, tmp_path = rehearsal
    code = live.main(["--check-only"], chain_factory=lambda state: chain)
    assert code == 0
    assert chain.clock == NOW_TS


def test_a_contract_without_the_features_fails_the_preflight_gate(rehearsal):
    chain, tmp_path = rehearsal
    old = DirectChain(chain.vm, chain.contract, list(chain.raw.values()),
                      info_override={"name": "Stele", "version": "0.1.0", "features": []})
    code = live.main(["--check-only"], chain_factory=lambda state: old)
    assert code == 1
    text = next((tmp_path / "reports").glob("live-e2e-*.md")).read_text()
    assert text.startswith("# Stele live end-to-end report - FAIL")
    assert "contract has every required feature" in text


def test_the_runner_is_resumable_after_an_interruption(rehearsal):
    chain, tmp_path = rehearsal
    state = _state()
    report = live.Report()
    scenario = live.Scenario(chain, report, state, 240, 480, tmp_path / "run.json")
    scenario.phase_funding()
    scenario.phase_charters()
    scenario.phase_filing()
    sent = len(report.txs)
    resumed = live.Report()
    again = live.Scenario(chain, resumed, json.loads((tmp_path / "run.json").read_text()), 240, 480, tmp_path / "run.json")
    again.phase_funding()
    again.phase_charters()
    again.phase_filing()
    # nothing that already happened is sent again: only expected-revert probes and cheap top-ups repeat
    repeated = [tx.label for tx in resumed.txs if tx.expected != "revert"]
    assert repeated == [], repeated
    again.phase_rulings()
    again.phase_finalize()
    again.phase_verify()
    again.phase_withdraw()
    assert not failed(resumed), "\n".join(failed(resumed))


class LegacyChain(DirectChain):
    def fee_mode(self):
        return "legacy", "sim_getFeeConfig: {'code': -32601, 'message': 'Method not found'}"


class FlakyChain(DirectChain):
    def fee_mode(self):
        return "unknown", "cannot reach https://studio.genlayer.com/api: timed out"


def test_a_legacy_endpoint_is_refused_with_an_explanation(rehearsal):
    chain, tmp_path = rehearsal
    legacy = LegacyChain(chain.vm, chain.contract, list(chain.raw.values()))
    code = live.main(["--check-only"], chain_factory=lambda state: legacy)
    assert code == 2
    text = next((tmp_path / "reports").glob("live-e2e-*.md")).read_text()
    assert "legacy Studio v0.121" in text and "Run aborted" in text


def test_an_unreachable_endpoint_is_never_mistaken_for_legacy(rehearsal):
    chain, tmp_path = rehearsal
    flaky = FlakyChain(chain.vm, chain.contract, list(chain.raw.values()))
    code = live.main(["--check-only"], chain_factory=lambda state: flaky)
    assert code == 1                       # a failed check, not an abort about legacy Studio
    text = next((tmp_path / "reports").glob("live-e2e-*.md")).read_text()
    assert "legacy Studio" not in text and "unknown" in text


def test_the_real_chain_detects_the_fee_path_from_the_rpc_error_code(monkeypatch):
    class Probe(live.GenLayerChain):
        def __init__(self, behaviour):          # no network, no accounts
            self.behaviour = behaviour

        def _rpc(self, method, params):
            if isinstance(self.behaviour, Exception):
                raise self.behaviour
            return self.behaviour

    assert Probe({"anything": 1}).fee_mode()[0] == "v0.123"
    assert Probe(live.ChainError("sim_getFeeConfig: {'code': -32601, 'message': 'Method not found'}")).fee_mode()[0] == "legacy"
    assert Probe(live.ChainError("sim_getFeeConfig: HTTP 502 from x: Bad gateway")).fee_mode()[0] == "unknown"
    assert Probe(live.ChainError("sim_getFeeConfig: cannot reach x: timed out")).fee_mode()[0] == "unknown"


@pytest.mark.parametrize("latency", [90, 180])
def test_the_default_windows_survive_a_slow_network(rehearsal, monkeypatch, latency):
    """With the default 7/12 minute windows the runner must tolerate slow transactions."""
    import sys
    monkeypatch.setattr(sys.modules[__name__], "TX_SECONDS", latency)
    chain, _ = rehearsal
    report = live.Report()
    live.Scenario(chain, report, _state(), 420, 720, None).run()
    assert not failed(report), "\n".join(failed(report))
    assert chain.now() - NOW_TS > latency * 40       # the run really was slow


def test_a_network_that_is_too_slow_aborts_with_guidance_instead_of_failing_silently(rehearsal, monkeypatch):
    import sys
    monkeypatch.setattr(sys.modules[__name__], "TX_SECONDS", 700)
    chain, _ = rehearsal
    with pytest.raises(live.ChainError, match="too close or already past"):
        live.Scenario(chain, live.Report(), _state(), 420, 720, None).run()
