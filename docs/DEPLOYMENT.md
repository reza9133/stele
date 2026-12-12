# Deploying and live-testing Stele on Studionet

Targets Studio v0.123 (Consensus v0.6, Chain ID 61999) and GenVM v0.4 (runner `v0.6.0-rc16`).

## 1. Prepare

```bash
python -m pip install -r requirements.txt
python scripts/preflight.py --write-schema      # must end with preflight=PASS
```

Preflight pins `GENVM_VERSION=v0.6.0-rc16`, lints the contract, regenerates the ABI against that
exact runner, and runs every Direct Mode test. It fails on any skipped test.

## 2. Deploy

```bash
python scripts/deploy.py
```

The deployer is the `founder` account stored in `.live/accounts.json` (git-ignored: it holds private
keys). The script tries `sim_fundAccount`; if the network refuses, send the printed address a little
GEN. The deployment carries explicit Consensus v0.6 `fees` and is reported as successful only if the
finalized leader receipt shows the constructor finished without error. The address is written to
`.live/deployed-address.txt`.

## 3. Live end-to-end run

```bash
python scripts/live_e2e.py --address 0xYourStele            # about 60-90 minutes of real time
python scripts/live_e2e.py --address 0xYourStele --check-only   # reachability only, sends nothing
scripts/run_live_e2e.sh --deploy                            # Codespace: gate, deploy, run, commit report
```

Seven throwaway accounts (`founder, ada, ben, cleo, dan, eve, stranger`) each hold a 1 GEN fee
buffer (v0.6 fees are paid from native GEN, also by expected-revert calls and by `withdraw_credit`)
plus up to 0.002 GEN of bonds. The script funds them with `sim_fundAccount` when it can and prints
exactly what to send otherwise; `--resume <run id>` continues an interrupted run.

What it does, in order: charter A passes the AI lint and opens; charter B (contradictory) is
linted; seven cases are filed, answered and withdrawn; `water` and `resale` are ruled and appealed
(a blind re-judgment); `onions` is filed after `resale` is final and is shown it as precedent;
`noise`, `tractor`, `shovel` and `onions` are ruled and finalized; every balance, standing counter
and the precedent registry is recomputed by an independent oracle and compared with the contract;
withdrawals verify `gained == credit - net_fee` with `0 <= net_fee <= 0.01 GEN`.

Windows default to a 7 minute reply window and a 12 minute appeal window. If your network is slow
and the runner stops with "deadline ... too close", start a fresh run with larger
`--reply-seconds` / `--appeal-seconds`.

### Reading the report

`reports/live-e2e-<time>.md` has three kinds of lines:

* **Hard checks.** Contract correctness against the independent oracle. All must pass.
* **Model behaviour (advisory).** Intended versus observed verdicts. A mismatch is information about
  the model on that run, not a contract defect, and never fails the run. The single exception is the
  unambiguous `resale` petition, which is a hard check: real validators must rule it a violation.
* **What the validators decided.** Verdict, confidence, citations, precedent stances, appeal outcome
  and holding for every case.

## 4. Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `FeeValueMustBeNonZero`, `FeesDistributionMissing`, `Transaction failed` at submission | The write was sent without `fees`. The scripts always send them; do not call the contract from your own code without `estimate_transaction_fees()`. |
| `invalid_contract malformed_runner` | Wrong runner header. Keep line 1 `# v0.4.0` and line 2 the `kzybg95x...` hash (preflight checks it). |
| "legacy Studio v0.121" abort | The endpoint does not answer `sim_getFeeConfig`. Use a Studio v0.123 endpoint. |
| 429 / 502 / 503 / 504 | Studionet allows about 60 requests per minute per IP. The runner paces itself (>= 1.5 s) and retries with backoff; run one instance at a time. |
| Lint rejected the consistent charter | A real validator set disagreed with the fixture. The runner aborts with the lint's note; start a fresh run. |
| An advisory line is "no" | The model ruled differently from the intent on that run. Read the rationale in the report. |
| Deployment finalizes with an error | Inspect `.live/receipts/<tx>.json`; the runner prints the leader's execution result. |
| Withdrawal `gained` check fails | Re-run `--resume`; the balance may not have settled. A genuine failure prints the net fee it observed. |

## 5. Using the contract from another dApp

Give users `file_case` / `reply_to_case` / `rule_case` flows, and read
`get_standing(founder, charter, address).status` to gate privileges, or cite
`get_case(...).final_verdict` and `final_holding` as the court's ruling. Remember that every write
needs `fees` on Studio v0.123: with `genlayer-js`, call
`client.estimateTransactionFees({ executionBudgetPerRound: ... })` for lifecycle writes and
`client.estimateTransactionFeesForWrite(...)` for `withdraw_credit`.

## Frontend

After deploying, put the new address into `ADDR` in `web/src/app.js`, run `npm run build` in `web/`, and publish `web/dist`. The site discovers wallets with EIP-6963 and asks the wallet to switch to Studionet (chain ID 61999).
