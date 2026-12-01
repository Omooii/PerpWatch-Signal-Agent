"""Read-only data feeds for the PerpWatch Signal Agent (HSK Chain Horizon).

Everything here is a READ: no keys, no wallet, no transactions.
  * Hyperliquid public API (funding, open interest, mark price) — no key.
  * HSKSwap Uniswap-v3 pools on HSK MAINNET (chain 177), read-only eth_call:
    the pools do NOT exist on HSK testnet (verified 27 Nov 2026: factory and
    all three pool addresses return 0x code on chain 133, and the testnet
    explorer search for "HSKSwap" is empty). The TWAP is therefore read from
    the live mainnet pools; the paper trades themselves are recorded on the
    testnet contracts. This is live data, not a mock — see DAY2.md.
  * Chainlink price feeds on HSK MAINNET, read off-chain via eth_call.
    Contracts cannot read them (read-whitelisted, "No access") — the agent
    reads them off-chain as the seatbelt, exactly as the research designed.

Prices are normalised to 6-decimal USDT units (what SignalRegistry /
GuardedVault store): price6 = price in USDT * 1e6.
"""
import json
import math
import time
import urllib.request

from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode

HYPERLIQUID_URL = "https://api.hyperliquid.xyz/info"

# Function selectors (verified with `cast sig`, 27 Nov 2026).
SEL_OBSERVE = bytes.fromhex("883bdbfd")
SEL_LATEST_ROUND_DATA = bytes.fromhex("feaf968c")

_TICK_BASE_LN = math.log(1.0001)


def tick_to_price6(tick, dec0, dec1):
    """Uniswap v3 tick -> price of token0 in token1, 6-decimal USDT units.

    price (token1 per token0, raw) = 1.0001**tick.
    Human price = raw * 10**(dec0 - dec1); price6 = human * 1e6.
    """
    raw = math.exp(tick * _TICK_BASE_LN)
    return int(round(raw * (10 ** (dec0 - dec1)) * 1_000_000))


def _post_json(url, payload, timeout=20, tries=5):
    """POST JSON with retries — the HSK testnet RPC sometimes drops a
    chunked response mid-body; a retry is cheaper than a failed cycle."""
    last = None
    for attempt in range(tries):
        req = urllib.request.Request(
            url, data=payload,
            headers={"Content-Type": "application/json",
                     "User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except Exception as e:  # noqa: BLE001 - retry, then raise below
            last = e
            time.sleep(1 + attempt)
    raise RuntimeError(f"POST {url} failed after {tries} tries: {last}")


def rpc_call(rpc_url, to, data, timeout=20):
    """One eth_call. Returns the raw returndata bytes."""
    payload = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "eth_call",
        "params": [{"to": to, "data": "0x" + data.hex()}, "latest"],
    }).encode()
    out = _post_json(rpc_url, payload, timeout=timeout)
    if "error" in out:
        raise RuntimeError(f"eth_call to {to} failed: {out['error']}")
    return bytes.fromhex(out["result"][2:])


def pool_twap(rpc_url, pool, dec0, dec1, seconds=300):
    """5-minute TWAP of a Uniswap v3 pool via observe([seconds, 0]).

    Returns (avg_tick, price6). Raises if the pool has no observations
    (e.g. cardinality too low) — the caller treats that as 'no signal',
    never as a made-up price.
    """
    data = SEL_OBSERVE + abi_encode(["uint32[]"], [[seconds, 0]])
    raw = rpc_call(rpc_url, pool, data)
    tick_cums, _liq_cums = abi_decode(["int56[]", "uint160[]"], raw)
    avg_tick = (tick_cums[1] - tick_cums[0]) // seconds
    return avg_tick, tick_to_price6(avg_tick, dec0, dec1)


def chainlink_price(rpc_url, feed):
    """latestRoundData() -> (price6, updated_at_unix).

    Chainlink answers have 8 decimals: price6 = answer / 1e8 * 1e6.
    """
    raw = rpc_call(rpc_url, feed, SEL_LATEST_ROUND_DATA)
    _round_id, answer, _started, updated_at, _answered_in = abi_decode(
        ["uint80", "int256", "uint256", "uint256", "uint80"], raw)
    if answer <= 0:
        raise RuntimeError(f"Chainlink feed {feed} returned non-positive answer")
    return answer // 100, updated_at


def hyperliquid_ctx(timeout=20):
    """metaAndAssetCtxs -> {name: {funding, open_interest, mark}}.

    Funding is the 8h funding rate (signed, e.g. -0.0000027). Mark is the
    mark price in USD. No key needed; public POST endpoint.
    """
    payload = json.dumps({"type": "metaAndAssetCtxs"}).encode()
    meta, ctxs = _post_json(HYPERLIQUID_URL, payload, timeout=timeout)
    out = {}
    for asset, ctx in zip(meta["universe"], ctxs):
        out[asset["name"]] = {
            "funding": float(ctx.get("funding") or 0.0),
            "open_interest": float(ctx.get("openInterest") or 0.0),
            "mark": float(ctx.get("markPx") or 0.0),
        }
    return out
