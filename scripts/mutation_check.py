#!/usr/bin/env python3
"""Mutation check: inject deliberate bugs into contracts/stele.py and confirm the suite catches each.

    python scripts/mutation_check.py                 # all mutants (about 8 minutes)
    python scripts/mutation_check.py "budget" "bond" # only mutants whose name contains a word

The contract is restored byte for byte afterwards (also on Ctrl-C). A SURVIVED mutant means a
behaviour that no test protects; the suite is expected to kill every one of them.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
SRC = 'contracts/stele.py'
orig = open(SRC).read()
MUTANTS=[
 ("refund filing bond to respondent", "            self._unlock_to(petitioner_hex, filing_bond)\n", "            self._unlock_to(respondent_hex, filing_bond)\n"),
 ("adverse party swapped", "return case.respondent if case.verdict == VIOLATION else case.petitioner", "return case.petitioner if case.verdict == VIOLATION else case.respondent"),
 ("follows check inverted", 'if stance == FOLLOWS and analysis["verdict"] != earlier:', 'if stance == FOLLOWS and analysis["verdict"] == earlier:'),
 ("reversal threshold off by one", 'if analysis["confidence"] < REVERSAL_CONFIDENCE:', 'if analysis["confidence"] <= REVERSAL_CONFIDENCE:'),
 ("petitioner injection not forced", '    if attempt == "petitioner":\n        # A petition', '    if attempt == "nobody":\n        # A petition'),
 ("affirmed bond to appellant", "                self._unlock_to(other, appeal_bond)\n                self._count_wei(charter_key, appellant, \"bonds_forfeited_wei\", appeal_bond)", "                self._unlock_to(appellant, appeal_bond)\n                self._count_wei(charter_key, appellant, \"bonds_forfeited_wei\", appeal_bond)"),
 ("ruling budget ignored", '        if self._ruling_exhausted(case):\n            raise gl.vm.UserError("[EXPECTED] Ruling budget exhausted for this case")\n', ''),
 ("finalize boundary", "            if now < int(case.appeal_by):\n                raise gl.vm.UserError(\"[EXPECTED] Appeal window is still open\")", "            if now <= int(case.appeal_by):\n                raise gl.vm.UserError(\"[EXPECTED] Appeal window is still open\")"),
 ("equivalence ignores injection flag", '    return (left["analysis"]["reviewer_instruction_attempt"]\n            == right["analysis"]["reviewer_instruction_attempt"])', '    return True'),
 ("precedent oldest first", "        position = int(charter.precedent_count) - 1\n        scanned = 0", "        position = 0\n        scanned = 0"),
 ("withdraw before spend", "        self._spend_credit(owner.as_hex.lower(), amount)\n        _send_gen(owner, u256(amount))", "        _send_gen(owner, u256(amount))\n        self._spend_credit(owner.as_hex.lower(), amount)"),
 ("strike on first ruling not final", '        if verdict == VIOLATION:\n            self._count(charter_key, respondent_hex, "strikes")', '        if verdict == VIOLATION and False:\n            self._count(charter_key, respondent_hex, "strikes")'),
 ("appeal not blind", '"You are not shown the earlier decision and must reach your own conclusion. "', '"You are not shown the earlier decision and must reach your own conclusion. " + "FIRSTHOLDING"'),
 ("tag not content bound", 'canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=True)', 'canonical = "x"'),
 ("inadmissible bond not forfeited", "            self._unlock_to(respondent_hex, filing_bond)\n            self._count_wei(charter_key, petitioner_hex, \"bonds_forfeited_wei\", filing_bond)", "            self._unlock_to(petitioner_hex, filing_bond)\n            self._count_wei(charter_key, petitioner_hex, \"bonds_forfeited_wei\", filing_bond)"),
 ("lint pass ignores conflicts", 'return LINT_FAIL if analysis["conflicts"] else LINT_PASS', 'return LINT_PASS'),
 ("reply window not enforced", '        if case.status != FILED or now >= int(case.reply_by):\n            raise gl.vm.UserError("[EXPECTED] Reply window is closed")', '        if case.status != FILED:\n            raise gl.vm.UserError("[EXPECTED] Reply window is closed")'),
 ("only founder may lint", "        key = self._charter_key(founder, charter_id)\n        charter = self.charters.get(key)\n        if charter is None:\n            raise gl.vm.UserError(\"[EXPECTED] Charter not found\")\n        if charter.status != DRAFT:", "        key = self._charter_key(founder, charter_id)\n        charter = self.charters.get(key)\n        if charter is None:\n            raise gl.vm.UserError(\"[EXPECTED] Charter not found\")\n        if charter.status not in (DRAFT, REJECTED):"),
]
only = sys.argv[1:]
results = []
try:
  for name, a, b in MUTANTS:
      if only and not any(o in name for o in only): continue
      if a not in orig:
          print("MISSING ANCHOR:", name); results.append((name,'anchor-missing')); continue
      open(SRC,'w').write(orig.replace(a,b,1))
      t=time.time()
      r=subprocess.run("python -m pytest tests/direct -x -q --deselect tests/direct/test_properties.py -p no:cacheprovider 2>&1 | tail -3", shell=True, capture_output=True, text=True, env=dict(os.environ, GENVM_VERSION="v0.6.0-rc16"))
      out=r.stdout
      killed = "failed" in out or "error" in out.lower()
      results.append((name, 'KILLED' if killed else 'SURVIVED'))
      print(f"{name:40s} {'KILLED' if killed else 'SURVIVED'}  ({time.time()-t:.0f}s)", flush=True)
finally:
  open(SRC, 'w').write(orig)


print('contract restored; survivors:', [n for n, s in results if s != 'KILLED'] or 'none')
