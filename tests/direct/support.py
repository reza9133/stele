"""Shared scenario helpers for the Stele Direct Mode tests."""

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

CONTRACT = "contracts/stele.py"
RUNNER = "v0.6.0-rc16"
NOW = "2026-10-01T12:00:00Z"
NOW_TS = int(datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc).timestamp())
HOUR = 3600
DAY = 24 * HOUR

FILING_BOND = 3 * 10**14
APPEAL_BOND = 5 * 10**14
MIN_BOND = 10**14
REPLY_WINDOW = HOUR
APPEAL_WINDOW = HOUR
RULING_WINDOW = 3 * DAY
PROBATION = 2
SUSPENSION = 3
CHARTER_ID = "meadow"
CONFIDENT = 92

TITLE = "Meadowbrook Community Garden Charter"
PREAMBLE = "Plots are tended by their members; shared space is shared fairly."
ARTICLES = [
    "Members may sell only produce they grew themselves on their own plot.",
    "Shared tools must be returned to the shed within 24 hours of use.",
    "No member may apply chemical pesticides on any plot.",
    "Disputes between members are first raised in writing with the steward.",
    "Machinery noise is prohibited before 8am and after 8pm.",
    "Each plot must be tended at least once every two weeks in the growing season.",
]

LINT_HEAD = r"(?s)^You are reviewing a draft community charter"
RULING_HEAD = r"(?s)^(?!.*independent fresh review).*You are an impartial judge of a community charter court"
APPEAL_HEAD = r"(?s)^You are an impartial judge of a community charter court\. This is an independent fresh review"


def at(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace("+00:00", "Z")


def clock(direct_vm):
    """Current block time of the direct VM as a unix timestamp."""
    return int(datetime.fromisoformat(direct_vm._datetime.replace("Z", "+00:00")).timestamp())


def warp_to(direct_vm, ts):
    """Move the clock forward to `ts`; never backwards."""
    direct_vm.warp(at(max(int(ts), clock(direct_vm))))


def advance(direct_vm, seconds):
    direct_vm.warp(at(clock(direct_vm) + int(seconds)))


def addr(value):
    return "0x" + value.hex().lower().removeprefix("0x")


def lint_json(conflicts=(), vague=(), confidence=CONFIDENT, note="Articles are consistent."):
    return json.dumps({
        "conflicts": [list(pair) for pair in conflicts],
        "vague_articles": list(vague),
        "confidence": confidence,
        "note": note,
    })


def ruling(verdict="violation", cited=(1,), stances=(), attempt="none", confidence=CONFIDENT,
           holding="Selling produce grown elsewhere breaches the own-produce rule.",
           rationale="The pleaded facts match the invoked article."):
    return {
        "verdict": verdict,
        "cited_articles": list(cited),
        "precedent_stances": list(stances),
        "reviewer_instruction_attempt": attempt,
        "confidence": confidence,
        "holding": holding,
        "rationale": rationale,
    }


@dataclass
class CaseSpec:
    """One case plus the ruling the mocked validators will give it."""

    name: str
    petitioner: bytes
    respondent: bytes
    invoked: tuple = (1,)
    facts: str = "The respondent sold tomatoes bought at a wholesaler at the weekly market."
    verdict: object = field(default_factory=ruling)
    appeal_verdict: object = None

    @property
    def case_id(self):
        return f"C-{self.name}"

    @property
    def marker(self):
        return f"CASE-{self.name.upper()}"

    @property
    def question(self):
        return f"Does conduct {self.marker} breach the charter?"

    def ruling_json(self, appeal=False):
        value = self.appeal_verdict if (appeal and self.appeal_verdict is not None) else self.verdict
        return json.dumps(value)


def deploy(direct_vm, direct_deploy):
    direct_vm.warp(NOW)
    return direct_deploy(CONTRACT, sdk_version=RUNNER)


def deposit(contract, direct_vm, who, amount):
    direct_vm.sender = who
    direct_vm.value = amount
    assert contract.deposit_credit() == amount
    direct_vm.value = 0


def create_charter(contract, direct_vm, founder, charter_id=CHARTER_ID, *, articles=None,
                   title=TITLE, preamble=PREAMBLE, filing_bond=FILING_BOND,
                   appeal_bond=APPEAL_BOND, reply_window=REPLY_WINDOW,
                   appeal_window=APPEAL_WINDOW, probation=PROBATION, suspension=SUSPENSION):
    direct_vm.sender = founder
    return contract.create_charter(
        charter_id, title, preamble, list(ARTICLES if articles is None else articles),
        filing_bond, appeal_bond, reply_window, appeal_window, probation, suspension,
    )


def lint(contract, direct_vm, founder, charter_id=CHARTER_ID):
    direct_vm.sender = founder
    contract.lint_charter(charter_id)


def open_charter(contract, direct_vm, founder, charter_id=CHARTER_ID, **kwargs):
    """Create a charter and let a passing lint activate it."""
    create_charter(contract, direct_vm, founder, charter_id, **kwargs)
    direct_vm.mock_llm(LINT_HEAD, lint_json())
    lint(contract, direct_vm, founder, charter_id)


def serve(direct_vm, specs):
    """Mock the model for every case spec. Patterns are mutually exclusive per case."""
    for spec in specs:
        direct_vm.mock_llm(RULING_HEAD + r".*Question: [^\n]*" + spec.marker + r"\b", spec.ruling_json())
        direct_vm.mock_llm(APPEAL_HEAD + r".*Question: [^\n]*" + spec.marker + r"\b",
                           spec.ruling_json(appeal=True))


def file_case(contract, direct_vm, founder, spec, charter_id=CHARTER_ID, topup=True,
              bond=FILING_BOND, question=None, facts=None, invoked=None):
    if topup:
        deposit(contract, direct_vm, spec.petitioner, bond)
    direct_vm.sender = spec.petitioner
    return contract.file_case(
        addr(founder), charter_id, spec.case_id, addr(spec.respondent),
        list(spec.invoked if invoked is None else invoked),
        spec.question if question is None else question,
        spec.facts if facts is None else facts,
    )


def reply(contract, direct_vm, founder, spec, stance="admit", text="I did it but it is allowed.",
          charter_id=CHARTER_ID):
    direct_vm.sender = spec.respondent
    contract.reply_to_case(addr(founder), charter_id, spec.case_id, stance, text)


def rule(contract, direct_vm, founder, spec, caller=None, charter_id=CHARTER_ID):
    direct_vm.sender = caller if caller is not None else spec.petitioner
    contract.rule_case(addr(founder), charter_id, spec.case_id)


def appeal(contract, direct_vm, founder, spec, caller, charter_id=CHARTER_ID, topup=True,
           bond=APPEAL_BOND):
    if topup:
        deposit(contract, direct_vm, caller, bond)
    direct_vm.sender = caller
    contract.appeal_case(addr(founder), charter_id, spec.case_id)


def rule_appeal(contract, direct_vm, founder, spec, caller=None, charter_id=CHARTER_ID):
    direct_vm.sender = caller if caller is not None else spec.petitioner
    contract.rule_appeal(addr(founder), charter_id, spec.case_id)


def finalize(contract, direct_vm, caller, founder, spec, charter_id=CHARTER_ID):
    direct_vm.sender = caller
    contract.finalize_case(addr(founder), charter_id, spec.case_id)


def credit(contract, who):
    return contract.get_available_credit(addr(who))


def case_of(contract, founder, spec, charter_id=CHARTER_ID):
    return contract.get_case(addr(founder), charter_id, spec.case_id)


def charter_of(contract, founder, charter_id=CHARTER_ID):
    return contract.get_charter(addr(founder), charter_id)


def standing_of(contract, founder, who, charter_id=CHARTER_ID):
    return contract.get_standing(addr(founder), charter_id, addr(who))


def ruled_case(contract, direct_vm, founder, spec, charter_id=CHARTER_ID, reply_text=None):
    """File, optionally reply, wait out the reply window and obtain a first-instance ruling."""
    serve(direct_vm, [spec])
    file_case(contract, direct_vm, founder, spec, charter_id)
    if reply_text is not None:
        reply(contract, direct_vm, founder, spec, text=reply_text, charter_id=charter_id)
    else:
        warp_to(direct_vm, case_of(contract, founder, spec, charter_id)["reply_by"])
    rule(contract, direct_vm, founder, spec, charter_id=charter_id)


def settled_case(contract, direct_vm, founder, spec, charter_id=CHARTER_ID):
    """A case ruled and finalized without appeal."""
    ruled_case(contract, direct_vm, founder, spec, charter_id)
    warp_to(direct_vm, case_of(contract, founder, spec, charter_id)["appeal_by"])
    finalize(contract, direct_vm, spec.petitioner, founder, spec, charter_id)


def check_books(contract, addresses, charters=()):
    """Assert the whole ledger is internally consistent.

    addresses: every account that may hold credit or a bond.
    charters: (founder, charter_id) pairs whose cases may still lock bonds.
    """
    accounting = contract.get_accounting()
    held = sum(credit(contract, who) for who in addresses)
    assert held == accounting["total_credits"], "per-account credits must sum to the aggregate"
    bonds = 0
    for founder, charter_id in charters:
        total = charter_of(contract, founder, charter_id)["case_count"]
        listing = contract.list_cases(addr(founder), charter_id, 0, 20)
        seen = 0
        offset = 0
        while seen < total:
            page = contract.list_cases(addr(founder), charter_id, offset, 20)
            for entry in page["entries"]:
                case = contract.get_case(addr(founder), charter_id, entry["case_id"])
                if case["status"] in ("filed", "ruled"):
                    bonds += case["bond_wei"]
                elif case["status"] == "appealed":
                    bonds += case["bond_wei"] + case["appeal_bond_wei"]
                seen += 1
            offset += 20
            if not page["has_more"]:
                break
    assert bonds == accounting["total_locked_bonds"], "locked bonds must match open cases"
    assert accounting["accounted_liabilities"] == (
        accounting["total_credits"] + accounting["total_locked_bonds"]
    )
    return accounting
