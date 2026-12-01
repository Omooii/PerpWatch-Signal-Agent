#!/usr/bin/env python3
"""Read-only on-chain check: signalCount + signals(ids) on mainnet."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import loop  # noqa: E402
import grader  # noqa: E402

ASSET_NAMES = {
    "0xefd4bc9afd210517803f293abab d701caeecdfd0".replace(" ", ""): "ETH",
    "0x6119ca49a79f5825c8b345f8d7ac36b272565b14": "BTC",
    "0xb210d2120d57b758ee163cff b43e73728c471cf1".replace(" ", ""): "HSK",
}


def main():
    rpc = loop.MAINNET_RPC
    agent = loop.Agent(dry_run=True, network="mainnet")
    count = loop.u256(loop.eth_call(rpc, loop.REGISTRY, grader.SEL_SIGNAL_COUNT))
    print("signalCount:", count)
    for sig_id in [int(x) for x in sys.argv[1:]]:
        if sig_id < 0 or sig_id >= count:
            print(sig_id, "no such signal")
            continue
        s = grader.read_signal(agent, sig_id, rpc)
        o = grader.read_outcome(agent, sig_id, rpc)
        print(sig_id, ASSET_NAMES.get(s["asset"].lower(), s["asset"]),
              "LONG" if s["is_long"] else "SHORT",
              "twap", s["twap6"], "ref", s["ref6"],
              "decision", s["decision_name"],
              "graded", o["graded"], "won", o["won"])


if __name__ == "__main__":
    main()
