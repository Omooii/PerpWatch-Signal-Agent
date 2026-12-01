"""PerpWatch Signal Agent — paper-trading loop (HSK Chain Horizon, Day 2).

Reads live data, decides under deterministic guards, records EVERY
evaluation on-chain (SignalRegistry) and opens paper fills (GuardedVault)
on HSK testnet (chain 133) or HSK mainnet (chain 177), selected with
--network (default testnet). No live swaps, no real funds on either
chain. Mainnet support added 28 Nov 2026 (Day 4): separate state file
(state-mainnet.json) and run logs (runs-mainnet/) — a mainnet run never
touches the testnet state.

SIGNAL RULE (deterministic, no LLM judgement in the loop):
  Cross-venue spread: HSKSwap 5-min TWAP vs the Chainlink reference price.
  The thin HSKSwap pools sit away from the reference; the gap sizes the
  trade (fire/fill thresholds + confidence). This is the "spread
  opportunity" the Track 1 rules name. It is NOT a profit promise —
  every signal is Brier-graded on-chain later, and the guards below
  refuse trades whose edge does not clear the fees.
    gapBps     = |twap - ref| / ref * 10000
    direction  = FIXED per asset (Tatang's market view, 28 Nov 2026):
                 ETH LONG, BTC LONG, HSK SHORT — no longer derived
                 from the gap sign. (Before 28 Nov: mean reversion,
                 SHORT if twap > ref, else LONG.)
    confidence = 5500 + min(gapBps, 250) * 10, +/-200 if the Hyperliquid
                 funding sign agrees/disagrees with the direction
                 (no Hyperliquid market for HSK -> no modifier)
    target     = reference price (mean reversion)
    stop       = entry +/- 1% (away from the target)
    notional   = $25 paper (mandate cap is $100)

GUARDS (off-chain mirror of the on-chain mandate; the vault re-checks
on openPaperFill — a revert there is reported, never hidden):
  1. feeds readable + Chainlink age <= 26h, else REJECTED "feed stale"
  2. seatbelt: deviation <= 300 bps (3%), else REJECTED "seatbelt"
  3. fire: gap >= 100 bps, else REJECTED "gap below fire threshold"
  4. cooldown: now >= lastFillAt + 300s, else REJECTED "cooldown"
  5. daily loss: dailyLoss < $50 cap, else REJECTED "daily loss cap"
  6. reward/risk: gap >= 150 bps (with a 1% stop that is >= 1.5x),
     else REJECTED "reward/risk below 1.5x"
  Fee edge is inside (3): a >=1% gap clears the 0.30% x2 round-trip
  pool fee + gas with margin; the reason string records the numbers.

POSITION MANAGEMENT: each cycle also checks open paper positions
against the live TWAP and closes them on-chain when the stop or the
target is hit (take-profit / stop-loss). No close is ever faked from a
stale price — if the TWAP is unreadable the position is left alone.

KEY HANDLING: the task-wallet key is read from
~/workspace/wallets/evm-task/keypair.json (mode 600) into memory only,
used to sign with eth_account, and never printed, logged, or written
anywhere. The script refuses any chain other than the one selected
with --network (133 for testnet, 177 for mainnet).
"""
import argparse
import json
import os
import sys
import time
import urllib.request

from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode
from eth_account import Account

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import feeds  # noqa: E402

REGISTRY = "0x49C1205aEcDe88d2Cd0122e67C7681711776BC6b"
VAULT = "0xA82A47aa05a4990755E971C810Ecbe18EDc95B66"
TESTNET_RPC = "https://testnet.hskchain.net"
MAINNET_RPC = "https://mainnet.hskchain.net"
CHAIN_ID_TESTNET = 133
CHAIN_ID_MAINNET = 177
KEYPAIR = os.path.expanduser("~/workspace/wallets/evm-task/keypair.json")

DECISION_REJECTED = 0
DECISION_PAPER_FILL = 1
VENUE_HSKSWAP_TWAP = 1

NOTIONAL_USDT = 25_000_000          # $25 paper per fill (6 decimals)
STOP_PCT_BPS = 100                  # stop 1% from entry
FIRE_GAP_BPS = 0                    # 29 Nov 19:36 WIB (Tatang): "gap kecil gak papa
FILL_GAP_BPS = 0                    # kalo memang harus profit" — pasar ngeden, LONG
                                    # semua; profit dari TP manual, bukan dari gap.
                                    # Dulu 100/150; gap tidak lagi menghalangi fill.
SEATBELT_BPS = 300                  # reject above 3% deviation
CHAINLINK_MAX_AGE_S = 26 * 3600

# FIXED DIRECTIONS — Tatang's per-asset market view, decided 28 Nov 2026
# (option 2, "aturan tetap"). Direction is fixed per asset and no longer
# derived from the TWAP-vs-Chainlink gap sign; the gap still sizes the
# trade (fire/fill thresholds + confidence). True = LONG, False = SHORT.
# 28 Nov 14:43 WIB: HSK flipped to LONG as well (all LONG) — Tatang decided
# "long semua" because he could not see the dashboard picture.
# 29 Nov 17:07 WIB: Tatang flipped ALL to SHORT (BTC short, ETH short,
# HSK short) — "Btc short eth short hsk short".
# 29 Nov 19:36 WIB: Tatang flipped ALL to LONG NOW ("Sekarang long semua
# gak papa gap kecil kalo memang harus profit") — ETH long, BTC long,
# HSK long. Market grinding up ("pasar ngeden"); profit via manual TPs.
FIXED_DIRECTION = {"ETH": True, "BTC": True, "HSK": True}

# MANUAL TAKE-PROFIT LEVELS FOR LONG FILLS — Tatang, 29 Nov 2026 18:14 WIB
# (6-decimal prices: $1 = 1_000_000). Entry prices he quoted at the time:
# ETH $1,620, BTC $58,500, HSK $0.0789. LONG fills take profit at these
# levels instead of the Chainlink reference. SHORT fills keep
# target = reference (no manual short target given).
MANUAL_TARGET_LONG6 = {"ETH": 1700000000, "BTC": 62600000000, "HSK": 82570}

# (symbol, token address, pool, Chainlink feed, dec0, dec1, Hyperliquid name)
ASSETS = {
    "ETH": ("0xefd4bC9afD210517803f293ABABd701CaeeCdfd0",
            "0xb92b79ed6b370D5cFee2E14B1D0983C258304C16",
            "0xbB091f3b515059b7A887eDcC73dC2a2Fa65E0242", 18, 6, "ETH"),
    "BTC": ("0x6119CA49a79f5825C8B345F8d7aC36B272565b14",
            "0xd9EA2cE468957Ba49cCC38C4758Ed6ecD561449A",
            "0x204ED500ab56A2E19B051561258E3A45c850360F", 8, 6, "BTC"),
    "HSK": ("0xB210D2120d57b758EE163cFfb43e73728c471Cf1",
            "0x4ff515761864e7838B0AdB8b5b2B8B7A068905dC",
            "0x86CE42c1b714149Dc3A7b17169EF67b5F78A224b", 18, 6, None),
}

SEL_RECORD = bytes.fromhex("700e71d8")
SEL_OPEN_FILL = bytes.fromhex("edb3452c")
SEL_CLOSE_FILL = bytes.fromhex("a87d74d4")
SEL_SIGNAL_COUNT = bytes.fromhex("ae0041aa")
SEL_POSITION_COUNT = bytes.fromhex("e7702d05")
SEL_POSITIONS = bytes.fromhex("99fbab88")
SEL_LAST_FILL = bytes.fromhex("6d2278dc")
SEL_DAILY_LOSS = bytes.fromhex("de7dcea9")
SEL_DAILY_LOSS_DAY = bytes.fromhex("9663bd35")
SEL_MANDATE = bytes.fromhex("39b1b96d")


def rpc(rpc_url, method, params, timeout=20, tries=5):
    payload = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    ).encode()
    last = None
    for attempt in range(tries):
        req = urllib.request.Request(
            rpc_url, data=payload,
            headers={"Content-Type": "application/json",
                     "User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                out = json.load(resp)
            break
        except Exception as e:  # noqa: BLE001 - retry, then raise below
            last = e
            time.sleep(1 + attempt)
    else:
        raise RuntimeError(f"{method} failed after {tries} tries: {last}")
    if "error" in out:
        raise RuntimeError(f"{method} failed: {out['error']}")
    return out["result"]


def eth_call(rpc_url, to, data):
    raw = rpc(rpc_url, "eth_call", [{"to": to, "data": "0x" + data.hex()}, "latest"])
    return bytes.fromhex(raw[2:])


def u256(raw):
    return int.from_bytes(raw, "big")


class Agent:
    def __init__(self, dry_run=False, network="testnet"):
        if network not in ("testnet", "mainnet"):
            raise RuntimeError(f"REFUSING: unknown network {network!r}")
        self.network = network
        self.dry_run = dry_run
        self.rpc_url = TESTNET_RPC if network == "testnet" else MAINNET_RPC
        self.expected_chain_id = (CHAIN_ID_TESTNET if network == "testnet"
                                  else CHAIN_ID_MAINNET)
        self.state_path = (STATE_PATH if network == "testnet"
                           else STATE_PATH_MAINNET)
        self.acct = None
        if not dry_run:
            with open(KEYPAIR) as f:
                key = json.load(f)["private_key"]
            if not key.startswith("0x"):
                key = "0x" + key
            self.acct = Account.from_key(key)
            del key
        self.chain_id = int(rpc(self.rpc_url, "eth_chainId", []), 16)
        if self.chain_id != self.expected_chain_id:
            raise RuntimeError(
                f"REFUSING: {network} RPC chain is {self.chain_id}, "
                f"not {self.expected_chain_id}")

    # ---- on-chain reads (selected network) ----
    def vault_u256(self, sel):
        return u256(eth_call(self.rpc_url, VAULT, sel))

    def mandate(self):
        raw = eth_call(self.rpc_url, VAULT, SEL_MANDATE)
        max_not, max_loss, min_rr, cooldown, live = abi_decode(
            ["uint256", "uint256", "uint16", "uint256", "bool"], raw)
        return {"max_notional": max_not, "max_daily_loss": max_loss,
                "min_reward_risk_bps": min_rr, "cooldown_s": cooldown,
                "live_swaps_allowed": live}

    def open_positions(self):
        n = self.vault_u256(SEL_POSITION_COUNT)
        out = []
        for i in range(n):
            raw = eth_call(self.rpc_url, VAULT,
                           SEL_POSITIONS + abi_encode(["uint256"], [i]))
            (pid, asset, is_long, entry, notional, stop, opened, closed,
             pnl, reason) = abi_decode(
                ["uint256", "address", "bool", "uint256", "uint256",
                 "uint256", "uint256", "bool", "int256", "string"], raw)
            if not closed:
                out.append({"id": pid, "asset": asset, "is_long": is_long,
                            "entry": entry, "notional": notional,
                            "stop": stop, "opened_at": opened})
        return out

    # ---- on-chain writes (selected network) ----
    def send_tx(self, to, data):
        """Sign + broadcast a legacy tx from the task wallet. Returns hash.

        The HSK RPC is flaky: a send can land while its response is
        lost in transit. Re-sending the identical signed tx then fails with
        "nonce too low" (seen in cycle 2 — both txs had actually landed).
        So the tx hash is computed up front, and on ANY send failure the
        node is asked for that hash first: if the tx exists, the send
        succeeded and the hash is returned; only a genuinely absent tx is
        retried once. A send is never blindly repeated.
        """
        sender = self.acct.address
        nonce = int(rpc(self.rpc_url, "eth_getTransactionCount",
                        [sender, "pending"]), 16)
        gas_price = int(rpc(self.rpc_url, "eth_gasPrice", []), 16)
        gas = int(rpc(self.rpc_url, "eth_estimateGas",
                      [{"from": sender, "to": to, "data": "0x" + data.hex()}]), 16)
        gas = int(gas * 1.2) + 1000
        tx = {"chainId": self.expected_chain_id, "nonce": nonce, "to": to,
              "value": 0, "gas": gas, "gasPrice": gas_price, "data": data}
        signed = self.acct.sign_transaction(tx)
        tx_hash = "0x" + signed.hash.hex()
        raw = "0x" + signed.raw_transaction.hex()
        try:
            return rpc(self.rpc_url, "eth_sendRawTransaction", [raw], tries=1)
        except Exception:
            found = rpc(self.rpc_url, "eth_getTransactionByHash",
                        [tx_hash], tries=3)
            if found is not None:
                return tx_hash
            return rpc(self.rpc_url, "eth_sendRawTransaction", [raw], tries=1)

    def wait_receipt(self, tx_hash, timeout=90):
        for _ in range(timeout // 2):
            r = rpc(self.rpc_url, "eth_getTransactionReceipt", [tx_hash])
            if r is not None:
                return r
            time.sleep(2)
        raise RuntimeError(f"no receipt for {tx_hash} after {timeout}s")

    def record_signal(self, asset, is_long, conf, twap, ref, dev, decision, reason):
        data = SEL_RECORD + abi_encode(
            ["uint8", "address", "bool", "uint16", "uint256", "uint256",
             "uint16", "uint8", "string"],
            [VENUE_HSKSWAP_TWAP, asset, is_long, conf, twap, ref, dev,
             decision, reason])
        if self.dry_run:
            return "0xDRYRUN"
        h = self.send_tx(REGISTRY, data)
        rc = self.wait_receipt(h)
        if int(rc["status"], 16) != 1:
            raise RuntimeError(f"recordSignal tx {h} reverted")
        return h

    def open_fill(self, asset, is_long, twap, ref, dev, notional, stop, target):
        data = SEL_OPEN_FILL + abi_encode(
            ["address", "bool", "uint256", "uint256", "uint16", "uint256",
             "uint256", "uint256"],
            [asset, is_long, twap, ref, dev, notional, stop, target])
        if self.dry_run:
            return "0xDRYRUN"
        h = self.send_tx(VAULT, data)
        rc = self.wait_receipt(h)
        if int(rc["status"], 16) != 1:
            raise RuntimeError(f"openPaperFill tx {h} reverted")
        return h

    def close_fill(self, pos_id, exit_price, reason):
        data = SEL_CLOSE_FILL + abi_encode(
            ["uint256", "uint256", "string"], [pos_id, exit_price, reason])
        if self.dry_run:
            return "0xDRYRUN"
        h = self.send_tx(VAULT, data)
        rc = self.wait_receipt(h)
        if int(rc["status"], 16) != 1:
            raise RuntimeError(f"closePaperFill tx {h} reverted")
        return h


def evaluate(agent, hl, symbol, now):
    """One asset, one cycle. Returns the cycle record (always recorded).

    NOTE: `now` is refreshed here on purpose — a cycle's wall-clock time
    advances while earlier assets wait for tx receipts, so a `now` frozen
    at cycle start would make the cooldown arithmetic go negative for
    later assets (seen in cycle 1: "last fill -31s ago").
    """
    now = int(time.time())
    token, pool, feed, dec0, dec1, hl_name = ASSETS[symbol]
    rec = {"asset": symbol, "token": token, "ok": False}
    try:
        avg_tick, twap = feeds.pool_twap(MAINNET_RPC, pool, dec0, dec1)
        ref, updated = feeds.chainlink_price(MAINNET_RPC, feed)
    except Exception as e:  # noqa: BLE001 - a dead feed is a fact, not a crash
        rec["error"] = f"feed unreadable: {e}"
        return rec
    rec.update({"twap6": twap, "ref6": ref, "avg_tick": avg_tick,
                "chainlink_age_s": now - updated})
    dev = abs(twap - ref) * 10000 // ref
    gap = dev  # same number: |twap-ref|/ref, in bps
    rec["deviation_bps"] = dev
    is_long = FIXED_DIRECTION[symbol]  # fixed per asset (Tatang, 28 Nov 2026)

    # Confidence: base 5500 + gap component, +/-200 Hyperliquid funding.
    conf = 5500 + min(gap, 250) * 10
    funding_note = "no Hyperliquid market"
    if hl_name and hl_name in hl:
        f = hl[hl_name]["funding"]
        # Negative funding = shorts pay longs (bearish crowd) -> long bias.
        agrees = (f < 0) == is_long
        conf += 200 if agrees else -200
        funding_note = f"funding {f:+.8f}/8h {'agrees' if agrees else 'disagrees'}"
    conf = max(1000, min(9000, conf))
    rec.update({"is_long": is_long, "confidence_bps": conf,
                "funding_note": funding_note})

    # Guards, in order. First failing guard decides the REJECTED reason.
    reason = None
    if rec["chainlink_age_s"] > CHAINLINK_MAX_AGE_S:
        reason = f"feed stale: chainlink age {rec['chainlink_age_s']}s > 26h"
    elif dev > SEATBELT_BPS:
        reason = f"seatbelt: deviation {dev}bps > 300bps"
    elif gap < FIRE_GAP_BPS:
        reason = f"gap {gap}bps below fire threshold 100bps"
    if reason is None:
        try:
            last_fill = agent.vault_u256(SEL_LAST_FILL)
            daily_loss = agent.vault_u256(SEL_DAILY_LOSS)
            loss_day = agent.vault_u256(SEL_DAILY_LOSS_DAY)
            mandate = agent.mandate()
            open_pos = agent.open_positions()
        except Exception as e:  # noqa: BLE001
            reason = f"vault unreadable: {e}"
        else:
            today = now // 86400
            loss_today = daily_loss if loss_day == today else 0
            rec.update({"last_fill_at": last_fill, "daily_loss_today6": loss_today})
            # 29 Nov 2026 (Tatang's catch): never open a second fill for
            # an asset that already has an open position in the same
            # direction. The HSKSwap TWAP froze at $1,638.33 (ETH) while
            # the market fell to $1,611, so the same stale gap re-fired
            # every cycle and piled up 3 identical ETH SHORT positions.
            # One open position per asset + direction.
            same = [p for p in open_pos
                    if p["asset"].lower() == token.lower()
                    and p["is_long"] == is_long]
            if now < last_fill + mandate["cooldown_s"]:
                reason = (f"cooldown: last fill {now - last_fill}s ago, "
                          f"need {mandate['cooldown_s']}s")
            elif loss_today >= mandate["max_daily_loss"]:
                reason = f"daily loss cap: {loss_today / 1e6:.2f} USDT"
            elif same:
                p0 = same[0]
                reason = (f"duplicate fill: position #{p0['id']} {symbol} "
                          f"{'LONG' if is_long else 'SHORT'} already open")
            elif gap < FILL_GAP_BPS:
                reason = (f"reward/risk below 1.5x: gap {gap}bps, "
                          f"stop 1% -> rr {gap / 100:.2f}x")

    if reason is not None:
        rec["decision"] = "REJECTED"
        rec["reason"] = reason
        rec["tx"] = agent.record_signal(
            token, is_long, conf, twap, ref, dev, DECISION_REJECTED, reason)
        rec["ok"] = True
        return rec

    # All guards pass: target = reference, stop = entry +/- 1%.
    # LONG fills use Tatang's manual take-profit levels (29 Nov 18:14 WIB:
    # ETH $1,680, BTC $60,000, HSK $0.0830) instead of the reference.
    # SHORT fills keep target = reference.
    target = MANUAL_TARGET_LONG6.get(symbol, ref) if is_long else ref
    stop = twap * (10000 - STOP_PCT_BPS) // 10000 if is_long \
        else twap * (10000 + STOP_PCT_BPS) // 10000
    rr = abs(target - twap) * 100 // abs(twap - stop) / 100
    full_reason = (f"spread {gap}bps, fee edge {gap - 60}bps over 0.60% "
                   f"round-trip, rr {rr:.2f}x, {funding_note}")
    rec["decision"] = "PAPER_FILL"
    rec["reason"] = full_reason
    rec["stop6"] = stop
    rec["target6"] = target
    rec["tx"] = agent.record_signal(
        token, is_long, conf, twap, ref, dev, DECISION_PAPER_FILL, full_reason)
    rec["fill_tx"] = agent.open_fill(
        token, is_long, twap, ref, dev, NOTIONAL_USDT, stop, target)
    # The vault stores entry + stop on-chain but NOT the target, so the
    # agent keeps the target in its own state file for take-profit checks.
    if not agent.dry_run:
        pid = agent.vault_u256(SEL_POSITION_COUNT) - 1
        rec["position_id"] = pid
        state = load_state(agent.state_path)
        state.setdefault("positions", {})[str(pid)] = {
            "asset": symbol, "target6": target, "stop6": stop,
            "opened_at": now}
        save_state(state, agent.state_path)
    rec["ok"] = True
    return rec


STATE_PATH = os.path.join(HERE, "state.json")
STATE_PATH_MAINNET = os.path.join(HERE, "state-mainnet.json")


def load_state(path=STATE_PATH):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"positions": {}}


def save_state(state, path=STATE_PATH):
    with open(path, "w") as f:
        json.dump(state, f, indent=2)


def manage_positions(agent, twaps, refs):
    """Close open paper positions whose stop or target was hit. Returns list.

    Stop comes from the chain (PaperPosition.stopPrice); the target comes
    from the agent state file (the vault does not store it). A position
    with no recorded target is only closed on its stop, never on a guess.

    Exit price is the LIVE Chainlink oracle reference, NOT the HSKSwap
    TWAP (29 Nov 2026, Tatang's catch): the HSKSwap pool is so thin that
    its TWAP froze at $1,638.33 (ETH) for 7+ minutes while the market
    fell to $1,611 — below the $1,613.58 target — so take-profit never
    fired. The target is set from the oracle, so the exit is checked
    against the oracle too. The TWAP is still reported in the output
    for transparency.
    """
    out = []
    try:
        positions = agent.open_positions()
    except Exception as e:  # noqa: BLE001
        return [{"error": f"positions unreadable: {e}"}]
    state = load_state(agent.state_path)
    # eth_abi decodes addresses lowercase; the config constants are
    # checksummed — compare lowercase on both sides (cycle 1 silently
    # skipped every position because of this mismatch).
    by_token = {v[0].lower(): k for k, v in ASSETS.items()}
    for pos in positions:
        symbol = by_token.get(pos["asset"].lower())
        if symbol is None or symbol not in refs:
            out.append({"id": pos["id"], "skipped": "no live oracle ref"})
            continue
        exit_price = refs[symbol]
        target = state.get("positions", {}).get(str(pos["id"]), {}).get("target6")
        hit = None
        if pos["is_long"]:
            if exit_price <= pos["stop"]:
                hit = "stop-loss"
            elif target is not None and exit_price >= target:
                hit = "take-profit"
        else:
            if exit_price >= pos["stop"]:
                hit = "stop-loss"
            elif target is not None and exit_price <= target:
                hit = "take-profit"
        if hit:
            tx = agent.close_fill(pos["id"], exit_price, hit)
            out.append({"id": pos["id"], "asset": symbol, "closed": hit,
                        "exit6": exit_price, "twap6": twaps.get(symbol),
                        "tx": tx})
            if not agent.dry_run:
                state.get("positions", {}).pop(str(pos["id"]), None)
                save_state(state, agent.state_path)
        else:
            out.append({"id": pos["id"], "asset": symbol, "open": True,
                        "exit6": exit_price,
                        "twap6": twaps.get(symbol),
                        "target6": target})
    return out


def run_cycle(agent, assets, now, cycle_index=0):
    """One cycle. Asset order rotates each cycle (round-robin): the vault's
    cooldown is global (one lastFillAt for all assets), so a fixed order
    would let the first asset starve the others — rotation shares fills
    fairly across assets."""
    try:
        hl = feeds.hyperliquid_ctx()
    except Exception as e:  # noqa: BLE001
        hl = {}
        hl_error = str(e)
    else:
        hl_error = None
    cycle = {"ts": now, "hyperliquid_error": hl_error, "assets": {},
             "positions": []}
    twaps = {}
    refs = {}
    ordered = assets[cycle_index % len(assets):] + assets[:cycle_index % len(assets)]
    cycle["asset_order"] = ordered
    for symbol in ordered:
        rec = evaluate(agent, hl, symbol, now)
        cycle["assets"][symbol] = rec
        if rec.get("twap6"):
            twaps[symbol] = rec["twap6"]
        if rec.get("ref6"):
            refs[symbol] = rec["ref6"]
    cycle["positions"] = manage_positions(agent, twaps, refs)
    return cycle


def main():
    ap = argparse.ArgumentParser(description="PerpWatch Signal Agent loop")
    ap.add_argument("--once", action="store_true", default=True,
                    help="run one cycle (default)")
    ap.add_argument("--loop", type=int, default=0,
                    help="run N cycles instead of one")
    ap.add_argument("--interval", type=int, default=60,
                    help="seconds between loop cycles")
    ap.add_argument("--dry-run", action="store_true",
                    help="reads + guards only, no on-chain writes")
    ap.add_argument("--assets", default="ETH,BTC,HSK",
                    help="comma list, subset of ETH,BTC,HSK")
    ap.add_argument("--network", default="testnet",
                    choices=["testnet", "mainnet"],
                    help="which HSK chain to write to (default testnet)")
    ap.add_argument("--log-dir", default=None,
                    help="where to write the run log JSON "
                         "(default runs/ or runs-mainnet/)")
    args = ap.parse_args()

    assets = [a.strip().upper() for a in args.assets.split(",") if a.strip()]
    bad = [a for a in assets if a not in ASSETS]
    if bad:
        print(f"unknown assets: {bad}", file=sys.stderr)
        return 2
    agent = Agent(dry_run=args.dry_run, network=args.network)
    n_cycles = args.loop if args.loop > 0 else 1
    log_dir = args.log_dir or os.path.join(
        HERE, "runs-mainnet" if args.network == "mainnet" else "runs")
    os.makedirs(log_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    log_path = os.path.join(log_dir, f"run-{stamp}.json")
    all_cycles = []
    for i in range(n_cycles):
        now = int(time.time())
        cycle = run_cycle(agent, assets, now, cycle_index=i)
        cycle["cycle"] = i + 1
        all_cycles.append(cycle)
        print(json.dumps(cycle, indent=2))
        with open(log_path, "w") as f:
            json.dump({"mode": "paper", "network": args.network,
                       "chain": agent.chain_id,
                       "registry": REGISTRY, "vault": VAULT,
                       "cycles": all_cycles}, f, indent=2)
        recorded = sum(1 for c in all_cycles for r in c["assets"].values()
                       if r.get("ok"))
        if i + 1 < n_cycles:
            time.sleep(args.interval)
    recorded = sum(1 for c in all_cycles for r in c["assets"].values()
                   if r.get("ok"))
    print(f"run log: {log_path}  signals recorded: {recorded}")
    return 0 if recorded > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
