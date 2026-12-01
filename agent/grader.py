"""PerpWatch Signal Agent — Brier grader (HSK Chain Horizon, Day 3).

Grades recorded signals on-chain once their horizon has passed, by
calling SignalRegistry.gradeSignal(id, won, horizonPrice). Testnet
(chain 133) by default, mainnet (chain 177) with --network mainnet;
the same key handling as loop.py (task wallet key
from ~/workspace/wallets/evm-task/keypair.json, memory only, never
printed/logged/written). No live swaps, no real funds.

GRADING RULE (deterministic, documented — the same rule a judge can
recompute from the on-chain record):
  * Horizon: 24h after the signal's on-chain timestamp. Rationale: the
    signal is a mean-reversion bet (the thin HSKSwap pool price reverts
    toward the Chainlink reference); 24h gives the thin pools time to
    trade toward the reference. The horizon is FIXED at 24h for every
    signal (config.json said "horizon set per signal" — this is that
    choice, recorded here and in DAY3.md).
  * Horizon price: the 5-minute TWAP ENDING exactly at the horizon,
    read from the SAME mainnet pool the signal's entry TWAP came from,
    via Uniswap v3 observe([end+300, end]) where end = seconds ago of
    the horizon. This is a historical TWAP, not the current price.
  * Won (direction test — matches the contract's "did the signal
    direction pay off at horizon?"): LONG wins iff horizonPrice >
    twapPrice; SHORT wins iff horizonPrice < twapPrice.
  * Brier score is computed ON-CHAIN by gradeSignal from the recorded
    confidence: (confidence - outcome)^2 / 10000, outcome 10000 if won
    else 0. The grader recomputes it locally and cross-checks the
    stored value after each tx.
  * Mean reversion is ALSO recorded in the grade log (off-chain only):
    whether |horizon - ref| < |twap - ref|, i.e. the pool actually moved
    toward the reference. This is context, not the win rule — a signal
    can win on direction while the pool stays away from the reference.

FALLBACK (honest, not silent): if the pool's observation history does
not reach back to the horizon (observe() reverts — thin pools, few
observations), the grader falls back to the CURRENT 5-min TWAP and
records fallback=true + horizon_actual=now + the requested horizon in
the grade log. The on-chain grade still stores the horizonPrice
actually used, so anyone can recompute it. A fallback grade is a grade
at a longer horizon, not a fake 24h grade.

SCOPE: every recorded signal is graded, REJECTED ones included — a log
that only grades fills is worthless (the rejections are most of the
record). Already-graded signals are skipped (idempotent re-runs).

Usage:
    .venv/bin/python grader.py --dry-run     # report only, no txs
    .venv/bin/python grader.py               # grade due signals on-chain
    .venv/bin/python grader.py --network mainnet --dry-run
    .venv/bin/python grader.py --horizon-hours 24   # (default 24)
    .venv/bin/python grader.py --ids 0,3     # only these signal ids
Grade logs: agent/grades/grade-<UTC-stamp>.json (gitignored).
"""
import argparse
import json
import os
import sys
import time

from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import feeds  # noqa: E402
import loop  # noqa: E402

REGISTRY = loop.REGISTRY
VAULT = loop.VAULT
MAINNET_RPC = loop.MAINNET_RPC
ASSETS = loop.ASSETS

SEL_SIGNALS = bytes.fromhex("47c740cd")
SEL_OUTCOMES = bytes.fromhex("eed2a147")
SEL_GRADE = bytes.fromhex("377f4944")
SEL_SIGNAL_COUNT = bytes.fromhex("ae0041aa")

DEFAULT_HORIZON_S = 24 * 3600


def signal_decision_name(d):
    return {0: "REJECTED", 1: "PAPER_FILL", 2: "LIVE_SWAP"}.get(d, "?")


def read_signal(agent, sig_id, rpc):
    raw = loop.eth_call(rpc, REGISTRY,
                        SEL_SIGNALS + abi_encode(["uint256"], [sig_id]))
    (ts, venue, asset, is_long, conf, twap, ref, dev, decision,
     reason) = abi_decode(
        ["uint64", "uint8", "address", "bool", "uint16", "uint256",
         "uint256", "uint16", "uint8", "string"], raw)
    return {"id": sig_id, "timestamp": ts, "venue": venue, "asset": asset,
            "is_long": is_long, "confidence_bps": conf, "twap6": twap,
            "ref6": ref, "deviation_bps": dev, "decision": decision,
            "decision_name": signal_decision_name(decision),
            "reason": reason}


def read_outcome(agent, sig_id, rpc):
    raw = loop.eth_call(rpc, REGISTRY,
                        SEL_OUTCOMES + abi_encode(["uint256"], [sig_id]))
    graded, won, horizon_price, brier = abi_decode(
        ["bool", "bool", "uint256", "uint256"], raw)
    return {"graded": graded, "won": won, "horizon_price6": horizon_price,
            "brier_bps": brier}


def twap_at_seconds_ago(pool, dec0, dec1, end_ago_s, window_s=300):
    """5-min TWAP ending `end_ago_s` seconds ago, via observe().

    observe([end+window, end]) returns the tick cumulatives at the two
    moments; the average tick over the window is their difference /
    window. Raises if the pool's observation history does not reach
    back that far (thin pools: few observations in the ring buffer).
    """
    data = feeds.SEL_OBSERVE + abi_encode(
        ["uint32[]"], [[end_ago_s + window_s, end_ago_s]])
    raw = feeds.rpc_call(MAINNET_RPC, pool, data)
    tick_cums, _liq = abi_decode(["int56[]", "uint160[]"], raw)
    avg_tick = (tick_cums[1] - tick_cums[0]) // window_s
    return feeds.tick_to_price6(avg_tick, dec0, dec1)


def brier_bps(confidence_bps, won):
    outcome = 10000 if won else 0
    diff = confidence_bps - outcome
    return (diff * diff) // 10000


def grade_one(agent, sig, horizon_s, now, dry_run, rpc):
    """Grade one signal. Returns the grade record (tx hash or dry-run)."""
    symbol = None
    for name, (token, _pool, _feed, _d0, _d1, _hl) in ASSETS.items():
        if token.lower() == sig["asset"].lower():
            symbol = name
            break
    if symbol is None:
        return {"id": sig["id"], "error": "unknown asset " + sig["asset"]}
    _token, pool, _feed, dec0, dec1, _hl = ASSETS[symbol]
    horizon_ts = sig["timestamp"] + horizon_s
    rec = {"id": sig["id"], "asset": symbol,
           "signal_ts": sig["timestamp"],
           "signal_time_utc": time.strftime(
               "%Y-%m-%d %H:%M:%S", time.gmtime(sig["timestamp"])),
           "horizon_s": horizon_s,
           "horizon_ts": horizon_ts,
           "horizon_time_utc": time.strftime(
               "%Y-%m-%d %H:%M:%S", time.gmtime(horizon_ts)),
           "decision": sig["decision_name"],
           "confidence_bps": sig["confidence_bps"],
           "twap6": sig["twap6"], "ref6": sig["ref6"]}
    if now < horizon_ts:
        rec["status"] = "not_due"
        rec["due_in_s"] = horizon_ts - now
        return rec
    end_ago = now - horizon_ts
    try:
        horizon_price = twap_at_seconds_ago(pool, dec0, dec1, end_ago)
        rec["horizon_price6"] = horizon_price
        rec["horizon_price_source"] = "observe([end+300,end]) at horizon"
        rec["fallback"] = False
        rec["horizon_actual_ts"] = horizon_ts
    except Exception as e:  # noqa: BLE001 - thin-pool history gap
        current = feeds.pool_twap(MAINNET_RPC, pool, dec0, dec1)[1]
        rec["horizon_price6"] = current
        rec["horizon_price_source"] = (
            "FALLBACK current 5-min TWAP (observe() reverted: "
            f"{e}); horizon_actual=now")
        rec["fallback"] = True
        rec["horizon_actual_ts"] = now
    hp = rec["horizon_price6"]
    won = hp > sig["twap6"] if sig["is_long"] else hp < sig["twap6"]
    reverted = abs(hp - sig["ref6"]) < abs(sig["twap6"] - sig["ref6"])
    rec.update({"won": won, "expected_brier_bps": brier_bps(
        sig["confidence_bps"], won),
        "mean_reverted_toward_ref": reverted,
        "dist_to_ref_then_bps": abs(sig["twap6"] - sig["ref6"]) * 10000 // sig["ref6"],
        "dist_to_ref_now_bps": abs(hp - sig["ref6"]) * 10000 // sig["ref6"]})
    if dry_run:
        rec["status"] = "would_grade"
        return rec
    data = SEL_GRADE + abi_encode(
        ["uint256", "bool", "uint256"], [sig["id"], won, hp])
    tx_hash = agent.send_tx(REGISTRY, data)
    receipt = agent.wait_receipt(tx_hash)
    if int(receipt["status"], 16) != 1:
        raise RuntimeError(f"gradeSignal tx {tx_hash} reverted")
    stored = read_outcome(agent, sig["id"], rpc)
    if not stored["graded"] or stored["brier_bps"] != rec["expected_brier_bps"]:
        raise RuntimeError(
            f"grade {sig['id']} stored brier {stored} != expected "
            f"{rec['expected_brier_bps']}")
    rec["status"] = "graded"
    rec["tx"] = tx_hash
    rec["stored_brier_bps"] = stored["brier_bps"]
    return rec


def main():
    ap = argparse.ArgumentParser(description="Brier-grade recorded signals")
    ap.add_argument("--dry-run", action="store_true",
                    help="report only, no on-chain writes")
    ap.add_argument("--network", default="testnet",
                    choices=["testnet", "mainnet"],
                    help="which contracts to grade (default testnet)")
    ap.add_argument("--horizon-hours", type=float, default=24,
                    help="grading horizon in hours (default 24)")
    ap.add_argument("--ids", default="",
                    help="comma list of signal ids to grade (default: all)")
    ap.add_argument("--log-dir", default=os.path.join(HERE, "grades"),
                    help="where to write the grade log JSON")
    args = ap.parse_args()
    horizon_s = int(args.horizon_hours * 3600)
    now = int(time.time())
    rpc = loop.MAINNET_RPC if args.network == "mainnet" else loop.TESTNET_RPC
    chain_id = 177 if args.network == "mainnet" else 133
    agent = loop.Agent(dry_run=args.dry_run, network=args.network)
    count = loop.u256(loop.eth_call(
        rpc, REGISTRY, SEL_SIGNAL_COUNT))
    ids = [int(x) for x in args.ids.split(",") if x.strip()] \
        if args.ids else list(range(count))
    results = []
    for sig_id in ids:
        if sig_id < 0 or sig_id >= count:
            results.append({"id": sig_id, "error": "no such signal"})
            continue
        sig = read_signal(agent, sig_id, rpc)
        outcome = read_outcome(agent, sig_id, rpc)
        if outcome["graded"]:
            results.append({"id": sig_id, "status": "already_graded",
                            "won": outcome["won"],
                            "brier_bps": outcome["brier_bps"],
                            "horizon_price6": outcome["horizon_price6"]})
            continue
        results.append(grade_one(agent, sig, horizon_s, now, args.dry_run,
                                 rpc))
    graded = [r for r in results if r.get("status") == "graded"]
    would = [r for r in results if r.get("status") == "would_grade"]
    not_due = [r for r in results if r.get("status") == "not_due"]
    skipped = [r for r in results if r.get("status") == "already_graded"]
    summary = {"mode": "dry-run" if args.dry_run else "live",
               "network": args.network,
               "chain": chain_id, "registry": REGISTRY,
               "horizon_hours": args.horizon_hours, "now": now,
               "now_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now)),
               "signal_count": count,
               "graded_now": len(graded), "would_grade": len(would),
               "not_due": len(not_due), "already_graded": len(skipped),
               "results": results}
    if graded or would:
        scored = graded + would
        mean_brier = sum(r["expected_brier_bps"] for r in scored) / len(scored)
        wins = sum(1 for r in scored if r["won"])
        summary["mean_brier_bps"] = round(mean_brier, 1)
        summary["wins"] = wins
        summary["n_scored"] = len(scored)
    print(json.dumps(summary, indent=2))
    os.makedirs(args.log_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(now))
    log_path = os.path.join(args.log_dir, f"grade-{stamp}.json")
    with open(log_path, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"grade log: {log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
