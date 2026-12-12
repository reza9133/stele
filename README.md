# Stele

**A charter court whose AI rulings become precedent for its own future rulings.**
An Intelligent Contract for GenLayer (Studio v0.123 / GenVM v0.4, Studionet).

A founder inscribes a short charter on chain. GenLayer validators first check the charter for
internal contradictions. Members then bring cases against each other, and validators rule on
how the charter applies to the conduct they plead. Every final ruling is indexed as precedent:
when a later case invokes the same articles, the contract picks the relevant earlier rulings
*deterministically*, quotes them to the validators, and then enforces the logical consequence of
what the model says about them. A ruling that claims to *follow* a precedent but reaches the
opposite verdict is incoherent, and consensus rejects it.

The model never touches money or standing. It produces one bounded verdict; deterministic code
turns the consensus verdict into bonds, strikes and a precedent registry.

> Stele decides how a charter applies to conduct that the parties plead. It does not find facts,
> verify identities, or give legal advice. Read [Known limits](#known-limits) before relying on it.

## Why this is not just "an AI judge"

| Piece | What the AI does | What the contract does |
| --- | --- | --- |
| **Charter lint** | Finds pairs of articles that directly contradict each other. | Opens the charter only on a decisive *pass*; a decisive *fail* rejects it for good. |
| **Ruling** | One verdict: `violation`, `no_violation`, `inadmissible`, `facts_in_dispute`. | Treats `facts_in_dispute` honestly (the court rules on law, not on contested facts), moves bonds, counts strikes. |
| **Precedent memory** | Says, per precedent, `follows`, `distinguishes` or `not_relevant`. | Selects the precedents (newest first, by article overlap, at most 3, scan bounded), and **rejects a ruling whose stance contradicts its verdict**. |
| **Appeal** | A blind re-judgment by a fresh validator set that is *not shown* the first ruling. | Reverses only on a *different decisive verdict at confidence 90+*; otherwise the ruling stands. |
| **Instruction attempts** | Flags a party that tries to instruct the judge. | A petitioner who does so is ruled `inadmissible` whatever the model says; the target is compensated. |
| **Standing** | Nothing. | Per-charter counters and a deterministic ladder: `good_standing` → `probation` → `suspended`. |

The Equivalence Principle is used the way it is meant to be: validators must reproduce the
**verdict and the instruction-attempt flag**. Cited articles, stances, confidence and prose are
metadata and never compared, so honest validators are not forced to agree on wording.

## Lifecycle

```
create_charter ──▶ lint_charter ──pass──▶ ACTIVE
(draft)               │
                      └─fail / budget spent──▶ REJECTED (no cases can ever be filed)

file_case ──▶ [reply_to_case admit|dispute]  (or silence = facts deemed admitted)
   │                    │
   │                    ▼
   └─ withdraw_case   rule_case ──decisive──▶ RULED ──appeal window──▶ finalize_case ──▶ FINAL
      (before any        │                      │                                        │
       ruling attempt)   └─undecided/failed     └─appeal_case ──▶ rule_appeal ──▶ FINAL  └─ precedent
                           (bounded retries)         (blind, 90+ to reverse)
```

* **Reply window.** The respondent may `admit` or `dispute` the pleaded facts. Silence means the
  facts are deemed admitted. A dispute only matters if the model finds it *material*; a
  conclusory denial does not put a fact in dispute.
* **Appeal.** Only the party who lost the first ruling can appeal, once, by posting the appeal bond.
* **Finalization is permissionless.** Anyone can close a case whose time is up.
* **Unruled cases lapse.** If validators cannot reach a decisive ruling within the budget, or no one
  asks, the case lapses after 3 days and the filing bond is refunded.

## Money

Pull-payment ledger, exactly like a bank balance: `deposit_credit` (payable) adds credit,
`withdraw_credit` sends the caller's whole credit. **No ruling, appeal or finalization emits a
transfer**, so there is no partial-failure state.

| Event | Filing bond | Appeal bond |
| --- | --- | --- |
| `violation`, `no_violation`, `facts_in_dispute`, withdrawn, lapsed | back to the petitioner | – |
| `inadmissible` (frivolous, hypothetical or abusive petition) | **to the respondent** (compensation) | – |
| Appeal **affirmed** | – | **to the other party** |
| Appeal **reversed** | – | back to the appellant |
| Appeal **inconclusive** (technical failure) | – | back to the appellant (a failure never forfeits a bond) |

The founder never receives money from rulings.

## Quick start

```bash
python -m pip install -r requirements.txt        # pinned: genlayer-py 0.19.0, genlayer-test 0.30.0, genvm-linter 0.11.0
python scripts/preflight.py                      # lint + ABI schema + every Direct Mode test (about 3 minutes)
python scripts/deploy.py                         # deploy to Studionet, prints the address
python scripts/live_e2e.py --address 0x...       # full live run, writes reports/live-e2e-*.md
# or, in a GitHub Codespace, everything in one command:
scripts/run_live_e2e.sh --deploy
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for funding, expected timings and troubleshooting.

## Contract API

Writes (all revert with an `[EXPECTED]` message on misuse):

| Method | Who | Notes |
| --- | --- | --- |
| `deposit_credit()` payable | anyone | credits the sender |
| `withdraw_credit()` | anyone with credit | native GEN back to the caller |
| `create_charter(id, title, preamble, articles[], filing_bond, appeal_bond, reply_window, appeal_window, probation_strikes, suspension_strikes)` | anyone | 3–12 articles of at most 400 characters; windows 2 minutes – 14 days |
| `lint_charter(id)` | founder | AI review; only a pass opens the charter |
| `file_case(founder, charter, case_id, respondent, invoked_articles[], question, facts)` | anyone | locks the filing bond; 1–3 invoked articles |
| `reply_to_case(founder, charter, case_id, stance, text)` | respondent | once, inside the reply window |
| `withdraw_case(...)` | petitioner | before any ruling attempt |
| `rule_case(...)` | petitioner, respondent or founder | AI first-instance ruling |
| `appeal_case(...)` | adverse party | locks the appeal bond |
| `rule_appeal(...)` | petitioner, respondent or founder | AI blind re-judgment |
| `finalize_case(...)` | anyone | applies bonds, strikes and precedent exactly once |

Reads: `get_info`, `get_accounting`, `get_available_credit`, `get_charter`, `get_case`,
`list_charters`, `list_cases` (newest first, paged), `get_charter_count`,
`get_precedents(founder, charter, invoked_articles[])` (what a new case would be shown),
`get_standing(founder, charter, address)`.

Other contracts and dApps can gate behaviour on `get_standing(...).status` or cite a
`get_case(...).final_verdict` / `final_holding` as an on-chain, machine-readable ruling.

## Limits and budgets (all deterministic)

| Item | Value |
| --- | --- |
| Articles | 3–12, 400 characters each |
| Question / facts / reply | 240 / 700 / 500 characters |
| Minimum bond | 0.0001 GEN |
| Decisive confidence | 80 (reversal on appeal: 90) |
| Ruling budget per case | 6 calls, 3 undecided assessments, cooldown 60 s doubling to 1 h |
| Lint budget per charter | 5 calls, 3 inconclusive assessments |
| Precedents shown | newest 3 overlapping, from the newest 64 |
| Ruling window | 3 days after the reply window; appeal ruling window 3 days |

## Tests

```bash
GENVM_VERSION=v0.6.0-rc16 python -m pytest tests/direct -q
```

* 331 Direct Mode tests against the unmodified contract: ledger, charters and lint, filing and
  replies, rulings and their failure modes, precedent selection and the coherence rule, appeals,
  settlement and the membership ladder, validator equivalence in both directions, prompt-injection
  and hostile-caller cases, and seeded random walks over the whole state machine with an
  independent oracle (illegal moves must revert and change nothing).
* The suite was **mutation-checked**: 18 deliberately injected bugs (wrong refund recipient,
  swapped appeal rights, inverted coherence check, off-by-one reversal threshold, missing budget
  check, transfer before state update, and others) were each caught. Reproduce with
  `python scripts/mutation_check.py`.
web/                            static frontend (five pages, docs, demo video), built with `npm run build`
.github/workflows/pages.yml     optional GitHub Pages deploy of web/dist
* `tests/direct/test_live_runner_rehearsal.py` runs the real `scripts/live_e2e.py` Scenario
  against the real contract through a simulated chain, so the runner itself is debugged before it
  ever spends real time on Studionet.

## Known limits

* **Law, not facts.** A text-only court cannot verify what happened. A material factual dispute
  ends as `facts_in_dispute` with bonds returned and no strike. Admitted or undenied facts are
  taken as established.
* **Leader-supplied prose.** Validators agree on the verdict and the instruction flag, not on the
  wording of `holding` and `rationale`. The holding of a final ruling is later quoted to
  validators as precedent; it is length-capped, stripped of invisible characters, fenced with a
  per-judgment tag that no text can predict, and only enters a prompt after the appeal window.
  The appeal is the safety valve against a bad precedent.
* **Model variance.** Borderline cases can come back undecided (below confidence 80) and retry;
  after the budget they lapse harmlessly with the bond refunded.
* **No identity layer.** Accounts are addresses. A party can use several.
* **Charters are immutable.** To change the law, inscribe a new charter.
* The contract is a testnet research artifact and has not been audited.

## Repository map

```
contracts/stele.py              the Intelligent Contract
scripts/preflight.py            release gate: lint, ABI schema, every test, deployable-source check
scripts/abi_schema.py           ABI generation against the exact runner Studionet executes
scripts/deploy.py               deploy to Studionet (with Consensus v0.6 fees)
scripts/live_e2e.py             real-network end-to-end run with an independent oracle and a report
scripts/run_live_e2e.sh         one command for a Codespace
scripts/mutation_check.py       inject deliberate bugs and confirm the tests catch each one
tests/direct/                   Direct Mode test suite
docs/DESIGN.md                  consensus design, threat model, invariants
docs/DEPLOYMENT.md              funding, timings, troubleshooting
artifacts/stele.abi.json        tracked ABI (preflight fails if it drifts)
reports/                        live reports are written here
```

## Web frontend (`web/`)

Live contract on Studionet: [`0x4a385CF6A6d6c8b017ee524D08F2e3ff0240c70e`](https://explorer-studio.genlayer.com/address/0x4a385CF6A6d6c8b017ee524D08F2e3ff0240c70e). The address is the `ADDR` constant in `web/src/app.js`; change it there after a redeploy.

```bash
cd web && npm install && npm run build   # static site in web/dist (generated, safe to delete)
```

Hosting: Cloudflare Pages (Git integration) with root directory `web`, build command `npm run build`, output directory `dist`, variable `NODE_VERSION=20`. Or GitHub Pages: Settings, Pages, Source: GitHub Actions. Any static host works.
