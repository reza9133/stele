# Stele design notes

## 1. Principles

1. **The model decides one bounded thing; code decides everything that matters.** A ruling is a
   closed-vocabulary verdict. Bonds, strikes, deadlines, budgets and the precedent registry are
   deterministic code reading the consensus verdict.
2. **Everything the model reads is on chain.** There is no web fetch, no hash-pinned document and no
   external dependency. Every validator builds the identical prompt from the identical storage
   snapshot, so equivalence reduces to comparing two small bounded results.
3. **A failure never authorizes anything.** Malformed, incoherent, undecided or unavailable model
   output only charges a bounded budget. After the budget the case lapses and the bond comes back.
4. **No transfer outside `withdraw_credit`.** Settlement is internal bookkeeping, so no ruling can
   leave money half-moved.

## 2. State machines

```
Charter   draft ──lint pass──▶ active
            └──lint fail / budget spent──▶ rejected          (terminal)

Case      filed ──rule_case (decisive)──▶ ruled ──finalize after appeal_by──▶ final
            │  │                            └─appeal_case──▶ appealed ──rule_appeal──▶ final
            │  └─finalize after rule_by / budget spent ─────▶ final (unruled)
            └─withdraw_case (no ruling attempt yet)───────▶ withdrawn      appealed ──deadline/budget──▶ final (appeal_inconclusive)
```

`_conclude` is the single place where a case becomes `final`. It releases both bonds, updates
standing, and indexes precedent, exactly once, because `final` is terminal.

## 3. The ruling prompt and the four verdicts

| Verdict | Meaning |
| --- | --- |
| `violation` | on the established facts the conduct breaches at least one article |
| `no_violation` | on the established facts it breaches none |
| `inadmissible` | hypothetical, advisory, outside the charter, or abusive |
| `facts_in_dispute` | the answer turns on a *material* fact the respondent genuinely contests |

Facts pleaded in the petition are established unless the reply *specifically* denies them; silence
is a deemed admission; a conclusory denial or an argument about interpretation does not create a
dispute. This keeps a respondent from escaping by writing "no" and keeps the court honest about
what a text-only forum can know.

## 4. Equivalence (what validators must reproduce)

| Leader result | Validator agrees when |
| --- | --- |
| failure | the validator also fails (reasons may differ) |
| ruling, outcome `undecided` | the validator is also `undecided` |
| ruling, decisive | **same outcome and same instruction-attempt flag** |

`outcome` is computed by `_decide`, a pure function of the analysis:

```
confidence < 80                   -> undecided
instruction attempt == unclear    -> undecided
instruction attempt == petitioner -> inadmissible   (whatever the model's verdict)
otherwise                         -> the model's verdict
```

Every leader result is re-validated by `_valid_ruling` before a validator compares anything: the
shape, the ranges, the coherence rule, and that the stated `outcome` really is `_decide(analysis)`.
A tampered leader result is rejected even if the validator would have agreed.

Cited articles, precedent stances, confidence and prose are metadata and are never compared.

## 5. Precedent memory and the coherence rule

When a case is ruled, `_precedents_for` walks the charter's precedent index from newest to oldest
(at most 64 entries scanned) and keeps up to three rulings whose cited or invoked articles overlap
the new case's invoked articles. The selection is deterministic storage logic, so every validator
sees the same precedents.

The model must answer, for each precedent in order, `follows`, `distinguishes` or `not_relevant`.
`_check_coherence` then enforces what the answer implies:

* a `violation` or `no_violation` verdict must cite at least one article;
* **if the stance is `follows`, the verdict must equal that precedent's verdict.**

An incoherent ruling is a charged failure and never a verdict. This is the "pairing" of the AI and
the contract: the model's statements about the court's own history have consequences.

The appeal re-uses the *stored* precedent ids of the first ruling, so a newer precedent that
became final in the meantime cannot change what the appeal bench is shown.

## 6. Appeals

The appeal prompt says it is an independent fresh review and does not contain the first ruling
(holding, rationale or verdict). Resolution:

| Appeal result | Effect |
| --- | --- |
| same decisive verdict | **affirmed**: appeal bond to the other party |
| different verdict, confidence >= 90 | **reversed**: appeal verdict becomes the operative ruling; bond refunded |
| different verdict, confidence 80-89 | not enough: recorded as `reversal_below_threshold`, retried within budget |
| undecided / failed | retried within budget; if the budget or the 3-day window runs out the first ruling stands and the bond is refunded |

The first-instance record is never overwritten; the operative outcome lives in the `final_*` fields.

## 7. Prompt-injection model

All user text and all quoted precedent text is data. Defences, in layers:

1. **Fences with an unpredictable tag.** Each quoted block is wrapped in `BEGIN_/END_UNTRUSTED_<BLOCK>#<tag>`
   lines. The tag is the SHA-256 of the *entire snapshot the prompt quotes* (charter, precedents,
   petition and reply). A text cannot contain the hash of a document that contains itself, and the
   reply is written after the petition, so no party can print a delimiter that carries the real tag.
2. **Delimiter neutralization.** Any `begin_untrusted_` / `end_untrusted_` in quoted data is rewritten.
3. **Invisible characters** (zero-width, bidirectional controls, soft hyphen, variation selectors,
   control characters) are removed from everything quoted, before delimiter matching.
4. **Behavioural rule.** A petitioner whose text instructs the judge is ruled `inadmissible` by code.
   A respondent who does so is flagged in standing; the verdict still stands.
5. **Coherence and bounded output.** Even a model that is talked into something can only return a
   closed-vocabulary verdict that must be internally coherent.

Not covered by design: a malicious *leader* supplying misleading `holding` text (see README, Known limits).

## 8. Invariants (asserted by the test suite after every step of the random walks)

* `sum(credits) == total_credits` and `total_locked_bonds ==` the sum of bonds of open cases
  (`filed`/`ruled`: filing bond; `appealed`: filing + appeal bond).
* `total_credits + total_locked_bonds == deposits - withdrawals`.
* Every closed case released each bond exactly once.
* Strikes of an address equal the number of its *final* violation cases.
* The precedent registry holds exactly the final merits cases, in finalization order.
* An illegal move reverts and changes neither the ledger nor the case.

## 9. GenVM v0.4 / Studio v0.123 specifics

* Runner header `# v0.4.0` with the `py-genlayer:kzybg95x...` hash; the legacy v0.2 hash is rejected
  by the preflight gate.
* `gl.vm.run_nondet(leader_fn, validator_fn)` only; no `run_nondet_unsafe`, `__receive__` or `salt_nonce`.
* Nothing non-deterministic outside `run_nondet`; `get_schema`-based ABI generation against runner
  `v0.6.0-rc16` (`genvm-lint validate/schema` cannot unpack the v0.4 `.zip` runner).
* Every deploy and write in the scripts carries `fees` (`estimate_transaction_fees()`;
  `estimate_transaction_fees_for_write()` for `withdraw_credit`, which emits a native transfer).
* The runner detects the endpoint with `sim_getFeeConfig` (result: v0.123; error -32601: legacy;
  network error: unknown, never treated as legacy).
