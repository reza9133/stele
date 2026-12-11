#!/usr/bin/env python3
"""Deploy contracts/stele.py to GenLayer Studionet and print where it lives.

    python scripts/deploy.py                      # uses .live/accounts.json (created on first use)
    python scripts/deploy.py --rpc-url https://studio.genlayer.com/api

The deployer is the "founder" test account of the live runner, so the same address can be reused
for `python scripts/live_e2e.py --address <printed address>`. Fund it first with a little GEN
(Studionet faucet or `sim_fundAccount`); the script tries `sim_fundAccount` itself.

Studio v0.123 (Consensus v0.6) charges a fee on every deployment, so the deployment carries an
explicit `fees` object from `estimate_transaction_fees()`. The script refuses to report success
unless the finalized leader receipt shows the constructor finished without error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import scripts.live_e2e as live  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--rpc-url", default=None)
    parser.add_argument("--wait-seconds", type=int, default=900)
    args = parser.parse_args(argv)
    live.STATE_DIR.mkdir(parents=True, exist_ok=True)
    keys_file = live.STATE_DIR / "accounts.json"
    state = {"keys": json.loads(keys_file.read_text()) if keys_file.exists() else {}}
    try:
        chain = live.GenLayerChain("0x" + "0" * 40, state, args.rpc_url, args.wait_seconds)
        keys_file.write_text(json.dumps(state["keys"], indent=2))
        founder = chain.address("founder")
        if chain.balance("founder") < live.FEE_BUFFER:
            chain.fund("founder", 2 * live.FEE_BUFFER)
        balance = chain.balance("founder")
        print(f"deployer: {founder} (balance {balance / live.GEN:.5f} GEN)")
        if balance < 10**16:
            print("The deployer needs a little GEN for the deployment fee. Fund it and run again.")
            return 2
        address = chain.deploy(live.CONTRACT_PATH.read_text())
    except live.ChainError as error:
        print(f"deployment failed: {error}")
        return 2
    (live.STATE_DIR / "deployed-address.txt").write_text(address + "\n")
    print(f"deployed Stele at {address}")
    print(f"explorer: {live.EXPLORER_ADDRESS}{address}")
    print("next: python scripts/live_e2e.py --address " + address)
    return 0


if __name__ == "__main__":
    sys.exit(main())
