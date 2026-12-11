"""Release gate: source rules, lint, SDK validation + ABI schema (runner v0.6.0-rc16), and every Direct Mode test."""

from __future__ import annotations

import ast
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"
CONTRACT = CONTRACTS / "stele.py"
SCHEMA = ROOT / "artifacts" / "stele.abi.json"
GENVM_VERSION = "v0.6.0-rc16"  # GenVM v0.4 runner served by Studio v0.123 (Consensus v0.6)
ABI_SCHEMA_TOOL = ROOT / "scripts" / "abi_schema.py"
WRITE_SCHEMA = "--write-schema" in sys.argv


SOURCES = sorted(CONTRACTS.glob("*.py"))
if SOURCES != [CONTRACT]:
    raise SystemExit(f"release gate requires only contracts/stele.py; found {[p.name for p in SOURCES]}")

raw = CONTRACT.read_bytes()
source = raw.decode("utf-8")
lines = source.splitlines()
version_match = re.search(r'^VERSION\s*=\s*"(\d+\.\d+\.\d+)"\s*$', source, re.MULTILINE)
header = re.fullmatch(r"# v(\d+\.\d+\.\d+)", lines[0]) if lines else None
# Line 1 is the GenVM runner marker (v0.4.0); VERSION is the contract's own semantic version.
if not version_match or not header or header.group(1) != "0.4.0":
    raise SystemExit("first line must be '# v0.4.0' and the source must define VERSION = \"x.y.z\"")
RUNNER_HASH = "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0"
LEGACY_V02_HASH = "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6"
if len(lines) < 2 or lines[1] != '# { "Depends": "' + RUNNER_HASH + '" }':
    raise SystemExit("second line must pin the GenVM v0.4 py-genlayer runner")
if LEGACY_V02_HASH in source:
    raise SystemExit("the legacy GenVM v0.2 runner hash must not appear: Studio v0.123 rejects it")
# GenVM v0.4 breaking changes: constructs that no longer exist must never come back.
FORBIDDEN = {
    r"run_nondet_unsafe": "use gl.vm.run_nondet(leader_fn, validator_fn)",
    r"salt_nonce": "use salted=gl.contract.Salted(N)",
    r"def __receive__": "use a named @gl.public.write.payable method",
    r"@gl\.public[^\n]*\n\s*def __\w+__": "dunder methods carry no @gl.public decorator",
    r"\bgas\s*=": "fixed gas overrides are obsolete with Consensus v0.6 fees",
}
for pattern, advice in FORBIDDEN.items():
    if re.search(pattern, source):
        raise SystemExit(f"forbidden GenVM v0.4 construct /{pattern}/: {advice}")
if "gl.vm.run_nondet(" not in source:
    raise SystemExit("the contract must use gl.vm.run_nondet")
REQUIRED_PINS = {"genlayer-py": "0.19.0", "genlayer-test": "0.30.0", "genvm-linter": "0.11.0"}
pins: dict[str, str] = {}
for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#"):
        continue
    # Exact stable pins, plus a lower bound for pytest (a test runner, not part of the release).
    pin = re.fullmatch(r"([A-Za-z0-9_.-]+)(==|>=)(\d+(?:\.\d+)*)", line)
    if not pin or (pin.group(2) == ">=" and pin.group(1) != "pytest"):
        raise SystemExit(f"release dependency must be pinned to a stable version: {line}")
    pins[pin.group(1)] = pin.group(3)
for package, version in REQUIRED_PINS.items():
    if pins.get(package) != version:
        raise SystemExit(f"requirements.txt must pin {package}=={version} (found {pins.get(package)})")
if "pytest" not in pins:
    raise SystemExit("requirements.txt must list pytest")

ast.parse(source, filename=str(CONTRACT))
subprocess.run([sys.executable, "-m", "compileall", "-q", "contracts", "tests", "scripts"],
               cwd=ROOT, check=True)

lint = shutil.which("genvm-lint") or shutil.which("genvm-lint.exe")
if not lint:
    candidate = Path(sys.executable).with_name("genvm-lint.exe" if os.name == "nt" else "genvm-lint")
    if candidate.exists():
        lint = str(candidate)
if not lint:
    raise SystemExit("genvm-lint is required; install requirements.txt")

env = os.environ.copy()
env["GENVM_VERSION"] = GENVM_VERSION
# Static safety rules. genvm-linter 0.11.0 cannot unpack the .zip runners of GenVM v0.4, so its
# ``validate`` / ``schema`` commands are replaced by scripts/abi_schema.py, which loads the SDK of
# the pinned runner the same way genlayer-test does.
subprocess.run([lint, "lint", str(CONTRACT)], cwd=ROOT, check=True, env=env)

with tempfile.TemporaryDirectory() as temp_dir:
    generated = Path(temp_dir) / "stele.abi.json"
    subprocess.run([sys.executable, str(ABI_SCHEMA_TOOL), str(CONTRACT), "--runner", GENVM_VERSION,
                    "--output", str(generated)], cwd=ROOT, check=True, env=env)
    if WRITE_SCHEMA:
        SCHEMA.parent.mkdir(exist_ok=True)
        SCHEMA.write_bytes(generated.read_bytes())
        print(f"wrote {SCHEMA.relative_to(ROOT)}")
    elif SCHEMA.exists() and generated.read_bytes() != SCHEMA.read_bytes():
        raise SystemExit("generated ABI differs from tracked artifacts/stele.abi.json "
                         "(run: python scripts/preflight.py --write-schema)")
    schema_state = "matches tracked file" if SCHEMA.exists() else "generated OK (no tracked copy yet)"

test_env = os.environ.copy()
test_env["GENVM_VERSION"] = GENVM_VERSION
test = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/direct", "-q"],
    cwd=ROOT, capture_output=True, text=True, env=test_env,
)
print(test.stdout, end="")
print(test.stderr, end="", file=sys.stderr)
if test.returncode:
    raise SystemExit(test.returncode)
summary = test.stdout + "\n" + test.stderr
# "12 passed, 3 warnings in 4.2s" is a clean run; warnings are tolerated, skips and failures are not.
tail = re.search(r"(?m)^=*\s*((?:\d+ \w+(?:, )?)+)\s+in\s[\d.]+s", summary)
if not tail:
    raise SystemExit("pytest summary count could not be verified")
counts = {word: int(number) for number, word in re.findall(r"(\d+) (\w+)", tail.group(1))}
passed, skipped, failed = counts.get("passed", 0), counts.get("skipped", 0), counts.get("failed", 0)
errors = counts.get("error", 0) + counts.get("errors", 0)
if not passed or skipped or failed or errors:
    raise SystemExit(f"release gate requires passing tests and zero skips: {passed=}, {skipped=}, {failed=}, {errors=}")

print(f"genvm_runner={GENVM_VERSION}")
print(f"contract_version={version_match.group(1)}")
print("genvm_header=v0.4.0")
print(f"contract_sha256={hashlib.sha256(raw).hexdigest()}")
print(f"contract_source_bytes={len(raw)}")
print(f"direct_mode_tests={passed}")
print(f"tests_skipped={skipped}")
print(f"tests_failed={failed}")
print("deployable_contract_sources=1")
print("lint=PASS")
print(f"schema={schema_state}")
print("preflight=PASS")
