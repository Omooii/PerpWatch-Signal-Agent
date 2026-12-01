"""PerpWatch Signal Agent — dashboard (HSK Chain Horizon, Day 3).

READ-ONLY. No key, no signing, no transactions — only eth_call reads
and the public feeds. Safe to run anywhere, as often as wanted.

What it shows (all from live data, nothing mocked):
  * Open paper positions with live running P&L (mark-to-market at the
    current 5-min TWAP, net of the 0.30% exit fee — the same formula
    GuardedVault.closePaperFill uses, so the number matches what a
    close would actually realise).
  * Closed positions with realised P&L + close reason.
  * The full signal log (every evaluation, fills AND rejections) with
    decisions, reasons, and Brier grades once graded.
  * The mandate as enforced on-chain + daily-loss / cooldown state.
  * The track record: mean Brier, win rate, split by decision/asset.

DATA HONESTY (shown on the page, not hidden): the TWAP prices come
from the HSKSwap pools on HSK MAINNET (read-only eth_call) because
the pools do not exist on testnet — the paper trades themselves are
recorded on the TESTNET contracts. Every price on the page carries
its fetch timestamp; if a feed is unreadable the page says so
instead of showing a stale or invented number.

Outputs:
  * terminal summary (stdout)
  * agent/dashboard/latest.json — machine-readable snapshot
  * agent/dashboard/index.html — static, self-contained page
    (no network requests when viewed; regenerate to refresh)

Usage:
    .venv/bin/python dashboard.py
    .venv/bin/python dashboard.py --out-dir agent/dashboard
"""
import argparse
import html
import json
import os
import sys
import time

from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import feeds  # noqa: E402
import loop  # noqa: E402

REGISTRY = loop.REGISTRY
VAULT = loop.VAULT
TESTNET_RPC = loop.TESTNET_RPC
MAINNET_RPC = loop.MAINNET_RPC
ASSETS = loop.ASSETS

NETWORKS = {
    "testnet": {"chain_id": 133, "name": "HSK Chain testnet",
                "rpc": TESTNET_RPC,
                "explorer": "https://testnet-explorer.hskchain.net"},
    "mainnet": {"chain_id": 177, "name": "HSK Chain mainnet",
                "rpc": MAINNET_RPC,
                "explorer": "https://hsk.blockscout.com"},
}

SEL_SIGNALS = bytes.fromhex("47c740cd")
SEL_OUTCOMES = bytes.fromhex("eed2a147")
SEL_POSITIONS = bytes.fromhex("99fbab88")
SEL_SIGNAL_COUNT = bytes.fromhex("ae0041aa")
SEL_POSITION_COUNT = bytes.fromhex("e7702d05")
SEL_MANDATE = bytes.fromhex("39b1b96d")
SEL_LAST_FILL = bytes.fromhex("6d2278dc")
SEL_DAILY_LOSS = bytes.fromhex("de7dcea9")
SEL_DAILY_LOSS_DAY = bytes.fromhex("9663bd35")

POOL_FEE_BPS = 30
WIB = 7 * 3600


def tdiv(a, b):
    """Integer division truncating toward zero (Solidity semantics)."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def fmt_price6(p6, symbol):
    if p6 is None:
        return "n/a"
    v = p6 / 1e6
    if symbol == "HSK":
        return f"${v:,.6f}"
    if v >= 1000:
        return f"${v:,.2f}"
    return f"${v:,.4f}"


def fmt_usd6(u6):
    if u6 is None:
        return "n/a"
    sign = "-" if u6 < 0 else "+"
    return f"{sign}${abs(u6) / 1e6:,.4f}"


def fmt_ts(ts):
    if not ts:
        return "—"
    return time.strftime("%d %b %H:%M WIB", time.gmtime(ts + WIB))


def running_pnl6(pos, exit6):
    """Mark-to-market P&L net of the exit fee, exactly as
    GuardedVault.closePaperFill computes it (int256 math)."""
    notional = pos["notional"]
    entry = pos["entry"]
    diff = exit6 - entry if pos["is_long"] else entry - exit6
    pnl = tdiv(notional * diff, entry)
    pnl -= (notional * POOL_FEE_BPS) // 10000
    return pnl


def read_all(rpc):
    """Every on-chain fact the dashboard needs (read-only).

    The HSK testnet RPC drops connections intermittently (seen in Day 2
    and again on Day 3) — the whole read is retried up to 3 times before
    giving up, so one dropped connection does not kill the dashboard.
    """
    last = None
    for attempt in range(3):
        try:
            return _read_all_once(rpc)
        except Exception as e:  # noqa: BLE001 - retry, then raise below
            last = e
            time.sleep(5 + attempt * 5)
    raise RuntimeError(f"on-chain read failed after 3 tries: {last}")


def _read_all_once(rpc):
    """Every on-chain fact the dashboard needs (read-only)."""
    n_sig = loop.u256(loop.eth_call(rpc, REGISTRY, SEL_SIGNAL_COUNT))
    n_pos = loop.u256(loop.eth_call(rpc, VAULT, SEL_POSITION_COUNT))
    signals = []
    for i in range(n_sig):
        raw = loop.eth_call(rpc, REGISTRY,
                            SEL_SIGNALS + abi_encode(["uint256"], [i]))
        (ts, venue, asset, is_long, conf, twap, ref, dev, decision,
         reason) = abi_decode(
            ["uint64", "uint8", "address", "bool", "uint16", "uint256",
             "uint256", "uint16", "uint8", "string"], raw)
        raw_o = loop.eth_call(rpc, REGISTRY,
                              SEL_OUTCOMES + abi_encode(["uint256"], [i]))
        graded, won, horizon_price, brier = abi_decode(
            ["bool", "bool", "uint256", "uint256"], raw_o)
        signals.append({
            "id": i, "timestamp": ts, "venue": venue, "asset": asset,
            "is_long": is_long, "confidence_bps": conf, "twap6": twap,
            "ref6": ref, "deviation_bps": dev, "decision": decision,
            "reason": reason, "graded": graded, "won": won,
            "horizon_price6": horizon_price, "brier_bps": brier})
    positions = []
    for i in range(n_pos):
        raw = loop.eth_call(rpc, VAULT,
                            SEL_POSITIONS + abi_encode(["uint256"], [i]))
        (pid, asset, is_long, entry, notional, stop, opened, closed,
         pnl, reason) = abi_decode(
            ["uint256", "address", "bool", "uint256", "uint256",
             "uint256", "uint256", "bool", "int256", "string"], raw)
        positions.append({
            "id": pid, "asset": asset, "is_long": is_long, "entry": entry,
            "notional": notional, "stop": stop, "opened_at": opened,
            "closed": closed, "pnl6": pnl, "close_reason": reason})
    raw_m = loop.eth_call(rpc, VAULT, SEL_MANDATE)
    max_not, max_loss, min_rr, cooldown, live = abi_decode(
        ["uint256", "uint256", "uint16", "uint256", "bool"], raw_m)
    mandate = {"max_notional_usdt": max_not / 1e6,
               "max_daily_loss_usdt": max_loss / 1e6,
               "min_reward_risk_bps": min_rr, "cooldown_s": cooldown,
               "live_swaps_allowed": live}
    last_fill = loop.u256(loop.eth_call(rpc, VAULT, SEL_LAST_FILL))
    daily_loss = loop.u256(loop.eth_call(rpc, VAULT, SEL_DAILY_LOSS))
    loss_day = loop.u256(loop.eth_call(rpc, VAULT, SEL_DAILY_LOSS_DAY))
    return {"signals": signals, "positions": positions, "mandate": mandate,
            "last_fill_at": last_fill, "daily_loss6": daily_loss,
            "daily_loss_day": loss_day}


def live_prices():
    """Live TWAP + Chainlink ref per asset (mainnet pools, read-only).
    A failed feed is reported as unavailable — never faked."""
    out = {}
    now = int(time.time())
    for symbol, (_token, pool, feed, dec0, dec1, _hl) in ASSETS.items():
        rec = {"symbol": symbol, "fetched_at": now}
        try:
            _tick, twap = feeds.pool_twap(MAINNET_RPC, pool, dec0, dec1)
            rec["twap6"] = twap
        except Exception as e:  # noqa: BLE001
            rec["twap6"] = None
            rec["twap_error"] = str(e)
        try:
            ref, updated = feeds.chainlink_price(MAINNET_RPC, feed)
            rec["ref6"] = ref
            rec["chainlink_age_s"] = now - updated
        except Exception as e:  # noqa: BLE001
            rec["ref6"] = None
            rec["ref_error"] = str(e)
        out[symbol] = rec
    return out


def build_snapshot(network="testnet"):
    if network not in NETWORKS:
        raise RuntimeError(f"REFUSING: unknown network {network!r}")
    net = NETWORKS[network]
    now = int(time.time())
    chain = read_all(net["rpc"])
    live = live_prices()
    by_token = {v[0].lower(): k for k, v in ASSETS.items()}
    state_path = (loop.STATE_PATH_MAINNET if network == "mainnet"
                  else loop.STATE_PATH)
    state = loop.load_state(state_path)
    positions = []
    for pos in chain["positions"]:
        symbol = by_token.get(pos["asset"].lower(), pos["asset"])
        target = state.get("positions", {}).get(
            str(pos["id"]), {}).get("target6")
        entry = {"id": pos["id"], "asset": symbol,
                 "direction": "LONG" if pos["is_long"] else "SHORT",
                 "entry6": pos["entry"], "notional_usdt": pos["notional"] / 1e6,
                 "stop6": pos["stop"], "target6": target,
                 "opened_at": pos["opened_at"], "closed": pos["closed"],
                 "close_reason": pos["close_reason"],
                 "realised_pnl6": pos["pnl6"] if pos["closed"] else None}
        if not pos["closed"]:
            lp = live.get(symbol, {})
            twap = lp.get("twap6")
            entry["current_twap6"] = twap
            entry["running_pnl6"] = running_pnl6(pos, twap) \
                if twap is not None else None
            if twap is not None:
                entry["dist_to_stop_bps"] = abs(
                    twap - pos["stop"]) * 10000 // pos["entry"]
                entry["dist_to_target_bps"] = (
                    abs(twap - target) * 10000 // pos["entry"]
                    if target is not None else None)
        positions.append(entry)
    signals = []
    for s in chain["signals"]:
        symbol = by_token.get(s["asset"].lower(), s["asset"])
        signals.append({
            "id": s["id"], "timestamp": s["timestamp"], "asset": symbol,
            "direction": "LONG" if s["is_long"] else "SHORT",
            "confidence_bps": s["confidence_bps"], "twap6": s["twap6"],
            "ref6": s["ref6"], "deviation_bps": s["deviation_bps"],
            "decision": {0: "REJECTED", 1: "PAPER_FILL",
                         2: "LIVE_SWAP"}.get(s["decision"], "?"),
            "reason": s["reason"], "graded": s["graded"], "won": s["won"],
            "horizon_price6": s["horizon_price6"],
            "brier_bps": s["brier_bps"]})
    graded = [s for s in signals if s["graded"]]
    mean_brier = (sum(s["brier_bps"] for s in graded) / len(graded)
                  if graded else None)
    wins = sum(1 for s in graded if s["won"])
    open_pos = [p for p in positions if not p["closed"]]
    closed_pos = [p for p in positions if p["closed"]]
    total_pnl = sum(p["realised_pnl6"] or 0 for p in closed_pos) + \
        sum(p["running_pnl6"] or 0 for p in open_pos)
    today = now // 86400
    loss_today = chain["daily_loss6"] if chain["daily_loss_day"] == today else 0
    return {
        "generated_at_utc": time.strftime("%Y-%m-%d %H:%M:%S",
                                          time.gmtime(now)),
        "generated_at_wib": time.strftime("%Y-%m-%d %H:%M:%S",
                                          time.gmtime(now + WIB)),
        "chain": {"id": net["chain_id"], "name": net["name"],
                  "registry": REGISTRY, "vault": VAULT,
                  "explorer": net["explorer"]},
        "data_note": ("TWAP prices are read LIVE from the HSKSwap pools "
                      "on HSK MAINNET (read-only eth_call). Paper trades "
                      "are recorded on the "
                      + ("MAINNET" if network == "mainnet" else "TESTNET")
                      + " contracts above. No price "
                      "on this page is mocked; a failed feed shows as "
                      "unavailable."),
        "live": live,
        "mandate": chain["mandate"],
        "mandate_state": {
            "last_fill_at": chain["last_fill_at"],
            "cooldown_remaining_s": max(
                0, chain["last_fill_at"]
                + chain["mandate"]["cooldown_s"] - now),
            "daily_loss_today_usdt": loss_today / 1e6},
        "positions": positions,
        "signals": signals,
        "summary": {
            "signals_total": len(signals),
            "signals_graded": len(graded),
            "mean_brier_bps": mean_brier,
            "direction_wins": wins,
            "positions_open": len(open_pos),
            "positions_closed": len(closed_pos),
            "total_pnl_usdt_net": total_pnl / 1e6},
    }


def render_html(snap):
    def esc(x):
        return html.escape(str(x))
    pos_rows = ""
    for p in snap["positions"]:
        if p["closed"]:
            pos_rows += (
                f"<tr><td>{p['id']}</td><td>{p['asset']}</td>"
                f"<td>{p['direction']}</td>"
                f"<td>{fmt_price6(p['entry6'], p['asset'])}</td>"
                f"<td>—</td><td>{fmt_price6(p['target6'], p['asset'])}</td>"
                f"<td>{fmt_usd6(p['realised_pnl6'])}</td>"
                f"<td>CLOSED · {esc(p['close_reason'] or '—')}</td></tr>")
        else:
            pnl = fmt_usd6(p["running_pnl6"]) if p["running_pnl6"] is not None \
                else "price n/a"
            pos_rows += (
                f"<tr><td>{p['id']}</td><td>{p['asset']}</td>"
                f"<td>{p['direction']}</td>"
                f"<td>{fmt_price6(p['entry6'], p['asset'])}</td>"
                f"<td>{fmt_price6(p['current_twap6'], p['asset'])}</td>"
                f"<td>{fmt_price6(p['target6'], p['asset'])}</td>"
                f"<td>{pnl}</td>"
                f"<td>OPEN · stop {fmt_price6(p['stop6'], p['asset'])} · "
                f"opened {fmt_ts(p['opened_at'])}</td></tr>")
    sig_rows = ""
    for s in sorted(snap["signals"], key=lambda x: -x["id"]):
        grade = (f"{'WON' if s['won'] else 'LOST'} · Brier {s['brier_bps']}"
                 if s["graded"] else "not graded")
        sig_rows += (
            f"<tr><td>{s['id']}</td><td>{fmt_ts(s['timestamp'])}</td>"
            f"<td>{s['asset']}</td><td>{s['direction']}</td>"
            f"<td>{s['confidence_bps'] / 100:.1f}%</td>"
            f"<td>{fmt_price6(s['twap6'], s['asset'])}</td>"
            f"<td>{fmt_price6(s['ref6'], s['asset'])}</td>"
            f"<td>{s['deviation_bps']} bps</td><td>{s['decision']}</td>"
            f"<td>{esc(s['reason'])}</td><td>{grade}</td></tr>")
    m = snap["mandate"]
    ms = snap["mandate_state"]
    s = snap["summary"]
    live_rows = ""
    for sym, lp in snap["live"].items():
        live_rows += (
            f"<tr><td>{sym}</td>"
            f"<td>{fmt_price6(lp.get('twap6'), sym)}</td>"
            f"<td>{fmt_price6(lp.get('ref6'), sym)}</td>"
            f"<td>{lp.get('chainlink_age_s', 'n/a')}s</td>"
            f"<td>{fmt_ts(lp['fetched_at'])}</td></tr>")
    mean_brier = (f"{s['mean_brier_bps']:.1f}"
                  if s["mean_brier_bps"] is not None else "—")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>PerpWatch Signal Agent — dashboard (HSK {esc(snap['chain']['name'])})</title>
<style>
body{{font-family:system-ui,sans-serif;background:#0d1117;color:#e6edf3;
margin:0;padding:24px;max-width:1100px}}
h1{{font-size:22px}}h2{{font-size:17px;margin-top:28px;border-bottom:1px
solid #30363d;padding-bottom:6px}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
td,th{{border:1px solid #30363d;padding:6px 8px;text-align:left;
vertical-align:top}}th{{background:#161b22}}
.note{{background:#1c2b1a;border:1px solid #3fb95055;padding:10px 14px;
border-radius:6px;font-size:13px}}
.warn{{background:#2b1d0a;border:1px solid #d2992255;padding:10px 14px;
border-radius:6px;font-size:13px}}
code{{background:#161b22;padding:2px 5px;border-radius:4px}}
.small{{color:#8b949e;font-size:12px}}
</style></head><body>
<h1>PerpWatch Signal Agent — dashboard</h1>
<p class="small">{esc(snap['chain']['name'])} (chain {snap['chain']['id']}) · SignalRegistry
<code>{snap['chain']['registry']}</code> · GuardedVault
<code>{snap['chain']['vault']}</code><br>
Generated {esc(snap['generated_at_wib'])} WIB
({esc(snap['generated_at_utc'])} UTC) ·
<a href="{esc(snap['chain']['explorer'])}">explorer</a></p>
<div class="note"><b>Data honesty:</b> {esc(snap['data_note'])}</div>
<h2>Live prices (fetched now, mainnet pools read-only)</h2>
<table><tr><th>Asset</th><th>TWAP 5-min</th><th>Chainlink ref</th>
<th>Feed age</th><th>Fetched</th></tr>{live_rows}</table>
<h2>Track record</h2>
<p>Signals: <b>{s['signals_total']}</b> · Graded (24h horizon, Brier):
<b>{s['signals_graded']}</b> · Mean Brier: <b>{mean_brier}</b>
(lower is better; 2500 = coin-flip at 50% confidence) ·
Direction wins: <b>{s['direction_wins']}/{s['signals_graded']}</b> ·
Positions open: <b>{s['positions_open']}</b> · Closed:
<b>{s['positions_closed']}</b> · Total P&amp;L (paper, net of 0.30% fees):
<b>{s['total_pnl_usdt_net']:+.4f} USDT</b></p>
<h2>Positions (paper — no real funds)</h2>
<table><tr><th>#</th><th>Asset</th><th>Dir</th><th>Entry</th>
<th>Live TWAP</th><th>Target</th><th>P&amp;L (net)</th><th>Status</th></tr>
{pos_rows}</table>
<h2>Mandate (enforced on-chain by GuardedVault)</h2>
<p>Max notional/fill: <b>${m['max_notional_usdt']:,.0f}</b> · Max daily
loss: <b>${m['max_daily_loss_usdt']:,.0f}</b> (today:
<b>${ms['daily_loss_today_usdt']:,.2f}</b>) · Min reward/risk:
<b>{m['min_reward_risk_bps'] / 100:.1f}x</b> · Cooldown:
<b>{m['cooldown_s']}s</b> (remaining: <b>{ms['cooldown_remaining_s']}s</b>)
· Live swaps allowed: <b>{m['live_swaps_allowed']}</b> (paper only)</p>
<p class="small">Changing the mandate is owner-only
(<code>setMandate(maxNotional, maxDailyLoss, minRewardRiskBps,
cooldown)</code> on GuardedVault). This dashboard never sends
transactions; it only displays the mandate.</p>
<h2>Signal log (every evaluation — fills AND rejections)</h2>
<table><tr><th>#</th><th>Time (WIB)</th><th>Asset</th><th>Dir</th>
<th>Conf</th><th>TWAP</th><th>Ref</th><th>Dev</th><th>Decision</th>
<th>Reason</th><th>Grade (24h)</th></tr>{sig_rows}</table>
<p class="small">Regenerate: <code>cd agent &amp;&amp;
.venv/bin/python dashboard.py</code> · Grader:
<code>.venv/bin/python grader.py --dry-run</code> (report) /
<code>.venv/bin/python grader.py</code> (grade due signals on-chain) ·
Loop: <code>.venv/bin/python loop.py --once</code></p>
</body></html>
"""


def main():
    ap = argparse.ArgumentParser(description="PerpWatch dashboard")
    ap.add_argument("--network", default="testnet",
                    choices=["testnet", "mainnet"],
                    help="which contracts to read (default testnet)")
    ap.add_argument("--out-dir", default=None,
                    help="where to write index.html + latest.json "
                         "(default agent/dashboard or "
                         "agent/dashboard-mainnet)")
    args = ap.parse_args()
    if args.out_dir is None:
        args.out_dir = os.path.join(
            HERE, "dashboard-mainnet" if args.network == "mainnet"
            else "dashboard")
    snap = build_snapshot(args.network)
    os.makedirs(args.out_dir, exist_ok=True)
    json_path = os.path.join(args.out_dir, "latest.json")
    html_path = os.path.join(args.out_dir, "index.html")
    with open(json_path, "w") as f:
        json.dump(snap, f, indent=2)
    with open(html_path, "w") as f:
        f.write(render_html(snap))
    s = snap["summary"]
    print(f"PerpWatch dashboard — {snap['generated_at_wib']} WIB")
    print(f"signals: {s['signals_total']} (graded {s['signals_graded']}, "
          f"mean Brier "
          f"{s['mean_brier_bps'] if s['mean_brier_bps'] is not None else '—'}"
          f", wins {s['direction_wins']}/{s['signals_graded']})")
    print(f"positions: {s['positions_open']} open, "
          f"{s['positions_closed']} closed, "
          f"total P&L (paper, net) {s['total_pnl_usdt_net']:+.4f} USDT")
    for p in snap["positions"]:
        if not p["closed"]:
            pnl = (f"{p['running_pnl6'] / 1e6:+.4f} USDT"
                   if p["running_pnl6"] is not None else "price n/a")
            print(f"  #{p['id']} {p['asset']} {p['direction']} "
                  f"entry {fmt_price6(p['entry6'], p['asset'])} "
                  f"now {fmt_price6(p['current_twap6'], p['asset'])} "
                  f"target {fmt_price6(p['target6'], p['asset'])} "
                  f"P&L {pnl}")
    print(f"wrote {html_path}")
    print(f"wrote {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
