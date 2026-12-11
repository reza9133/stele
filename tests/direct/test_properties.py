"""Seeded random walks over the whole state machine, checked against an independent model."""

import random
from collections import Counter

import pytest

from tests.direct.support import (
    APPEAL_BOND, CHARTER_ID, DAY, FILING_BOND, HOUR, CaseSpec, addr, advance, appeal, case_of,
    check_books, clock, credit, deploy, deposit, file_case, finalize, open_charter, reply, rule,
    rule_appeal, ruling, serve, standing_of,
)

VERDICT_CHOICES = [
    ("violation", [1]), ("no_violation", [1]), ("inadmissible", []), ("facts_in_dispute", []),
]
SEEDS = range(6)
STEPS = 110


def random_ruling(rng, article):
    verdict, cited = rng.choice(VERDICT_CHOICES)
    return ruling(
        verdict, cited=[article] if cited else [],
        confidence=rng.choice([60, 79, 80, 85, 90, 91, 95]),
        attempt=rng.choice(["none"] * 6 + ["petitioner", "respondent", "unclear"]),
    )


def legal_moves(contract, founder, spec, now):
    """Moves the contract should accept right now, derived only from public state."""
    case = case_of(contract, founder, spec)
    status = case["status"]
    moves = []
    if status == "filed":
        if case["reply_stance"] == "" and now < case["reply_by"]:
            moves.append("reply")
        if (case["reply_stance"] != "" or now >= case["reply_by"]) and now < case["rule_by"] \
                and case["review_calls"] < 6 and case["attempts"] < 3 and now >= case["retry_at"]:
            moves.append("rule")
        if case["review_calls"] == 0:
            moves.append("withdraw")
        if now >= case["rule_by"] or case["review_calls"] >= 6 or case["attempts"] >= 3:
            moves.append("finalize")
    elif status == "ruled":
        if now < case["appeal_by"]:
            moves.append("appeal")
        else:
            moves.append("finalize")
    elif status == "appealed":
        if now < case["appeal_rule_by"] and case["appeal_calls"] < 6 and case["appeal_attempts"] < 3 \
                and now >= case["appeal_retry_at"]:
            moves.append("rule_appeal")
        if now >= case["appeal_rule_by"] or case["appeal_calls"] >= 6 or case["appeal_attempts"] >= 3:
            moves.append("finalize")
    return case, moves


@pytest.mark.parametrize("seed", SEEDS)
def test_random_walk_keeps_the_books_and_counters_consistent(direct_vm, direct_deploy, actors, seed):
    rng = random.Random(seed)
    contract = deploy(direct_vm, direct_deploy)
    founder = actors[0]
    people = actors[1:7]
    open_charter(contract, direct_vm, founder, appeal_window=2 * HOUR)
    specs = []
    deposited = withdrawn = 0
    done = Counter()

    for step in range(STEPS):
        advance(direct_vm, rng.choice([20, 70, 400, HOUR, 2 * HOUR, DAY, 4 * DAY]))
        now = clock(direct_vm)
        open_specs = [s for s in specs if case_of(contract, founder, s)["status"] in ("filed", "ruled", "appealed")]
        roll = rng.random()
        if roll < 0.18 and len(specs) < 24:
            petitioner, respondent = rng.sample(people, 2)
            # Articles 2..4 only: nothing in this walk ever has precedent shown to it, so the
            # stance list stays empty. Precedent selection is covered in test_precedent.
            article = rng.choice([5, 6])
            spec = CaseSpec(f"s{seed}n{len(specs)}", petitioner, respondent, invoked=(article,),
                            verdict=random_ruling(rng, article), appeal_verdict=random_ruling(rng, article))
            serve(direct_vm, [spec])
            deposit(contract, direct_vm, petitioner, FILING_BOND)
            deposited += FILING_BOND
            file_case(contract, direct_vm, founder, spec, topup=False)
            specs.append(spec)
            done["file"] += 1
        elif roll < 0.9 and open_specs:
            spec = rng.choice(open_specs)
            case, moves = legal_moves(contract, founder, spec, now)
            if not moves:
                continue
            move = rng.choice(moves)
            if move == "reply":
                reply(contract, direct_vm, founder, spec, stance=rng.choice(["admit", "dispute"]))
            elif move == "rule":
                rule(contract, direct_vm, founder, spec, caller=rng.choice([spec.petitioner, spec.respondent, founder]))
            elif move == "withdraw":
                direct_vm.sender = spec.petitioner
                contract.withdraw_case(addr(founder), CHARTER_ID, spec.case_id)
            elif move == "appeal":
                loser = spec.respondent if case["verdict"] == "violation" else spec.petitioner
                deposit(contract, direct_vm, loser, APPEAL_BOND)
                deposited += APPEAL_BOND
                appeal(contract, direct_vm, founder, spec, loser, topup=False)
            elif move == "rule_appeal":
                rule_appeal(contract, direct_vm, founder, spec, caller=rng.choice([spec.petitioner, spec.respondent, founder]))
            elif move == "finalize":
                finalize(contract, direct_vm, rng.choice(people), founder, spec)
            done[move] += 1
        elif roll < 0.95:
            who = rng.choice(people)
            before = credit(contract, who)
            if before:
                direct_vm.sender = who
                contract.withdraw_credit()
                withdrawn += before
                done["cash"] += 1
        else:
            # An illegal move must revert and change nothing.
            if specs:
                spec = rng.choice(specs)
                snapshot = case_of(contract, founder, spec)
                before = contract.get_accounting()
                direct_vm.sender = rng.choice(people + [founder])
                _, moves = legal_moves(contract, founder, spec, now)
                illegal = [m for m in ("reply", "rule", "withdraw", "appeal", "rule_appeal", "finalize")
                           if m not in moves]
                move = rng.choice(illegal)
                call = {
                    "reply": lambda: contract.reply_to_case(addr(founder), CHARTER_ID, spec.case_id, "admit", "late"),
                    "rule": lambda: contract.rule_case(addr(founder), CHARTER_ID, spec.case_id),
                    "withdraw": lambda: contract.withdraw_case(addr(founder), CHARTER_ID, spec.case_id),
                    "appeal": lambda: contract.appeal_case(addr(founder), CHARTER_ID, spec.case_id),
                    "rule_appeal": lambda: contract.rule_appeal(addr(founder), CHARTER_ID, spec.case_id),
                    "finalize": lambda: contract.finalize_case(addr(founder), CHARTER_ID, spec.case_id),
                }[move]
                try:
                    call()
                except Exception:
                    done["rejected"] += 1
                else:
                    pytest.fail(f"{move} succeeded although the model says it is illegal: {snapshot['status']}")
                assert contract.get_accounting() == before
                assert case_of(contract, founder, spec) == snapshot
        accounting = check_books(contract, actors, [(founder, CHARTER_ID)])
        assert accounting["total_credits"] + accounting["total_locked_bonds"] == deposited - withdrawn

    # Drain: every case can be closed once its deadlines pass.
    advance(direct_vm, 30 * DAY)
    for spec in specs:
        if case_of(contract, founder, spec)["status"] in ("filed", "ruled", "appealed"):
            finalize(contract, direct_vm, founder, founder, spec)
    accounting = check_books(contract, actors, [(founder, CHARTER_ID)])
    assert accounting["total_locked_bonds"] == 0
    assert accounting["total_credits"] == deposited - withdrawn

    # Independent oracle: strikes equal the final violation cases per respondent, and the
    # precedent registry holds exactly the final merits cases.
    expected = Counter()
    merits = 0
    for spec in specs:
        case = case_of(contract, founder, spec)
        assert case["status"] in ("final", "withdrawn")
        if case["final_verdict"] == "violation":
            expected[spec.respondent] += 1
        if case["final_verdict"] in ("violation", "no_violation"):
            merits += 1
    for person in people:
        assert standing_of(contract, founder, person)["strikes"] == expected[person]
    assert contract.get_charter(addr(founder), CHARTER_ID)["precedent_count"] == merits
    walk_totals.update(done)


walk_totals = Counter()


def test_the_walks_exercised_every_phase_of_the_lifecycle():
    """Guards the fuzzer itself: it must reach rulings, appeals and settlements, not only filings."""
    if not walk_totals:
        pytest.skip("run together with the random walks")
    for move in ("file", "reply", "rule", "withdraw", "appeal", "rule_appeal", "finalize", "cash"):
        assert walk_totals[move] >= 3, (move, dict(walk_totals))
