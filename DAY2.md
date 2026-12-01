# Day 2 — 27 Nov 2026 (HSK Chain Horizon, Track 1)

**Repo:** `~/workspace/hackathons/hsk/perpwatch-signal-agent/`
**Deadline submit:** Thu 3 Dec 2026, 11:00 WIB.
**Status end of day 2:** the agent core is built and has run live on
testnet. 7 signals recorded on-chain (SignalRegistry), 2 paper fills open
(GuardedVault), all with real live data — no mocked prices anywhere.
**27/27 forge tests still pass.** Spent: ~0.0018 tHSK of testnet gas
(wallet 0.0981 → 0.0963 tHSK). $0 real money. Mainnet untouched.

## What was built

- `agent/feeds.py` — read-only data layer (stdlib `urllib` + `eth_abi`):
  Hyperliquid public API (funding/OI/mark), HSKSwap pool 5-min TWAP via
  `observe([300,0])`, Chainlink `latestRoundData()` off-chain.
- `agent/loop.py` — signal rule, deterministic guards, position
  management (stop-loss / take-profit closes), tx signing + sending with
  `eth_account`. Testnet-only guard: refuses to run unless the RPC chain
  is 133. Key read from `~/workspace/wallets/evm-task/keypair.json`
  (mode 600) into memory only; never printed, logged, or written.
- `agent/.venv/` — isolated venv (`eth-account` + `eth_abi`; system pip
  is PEP-668-blocked and user-site is disabled on this VM).
- `agent/README.md` — how to run. `agent/runs/` — run logs (one JSON
  per invocation). `agent/state.json` — open-position targets (the
  vault stores entry + stop on-chain but not the target).
- `agent/config.json` — unchanged (addresses/mandate from research).

## Live facts discovered (all verified 27 Nov, ~00:30–01:00 WIB)

1. **HSKSwap does NOT exist on testnet.** Factory + all three pools
   return `0x` code on chain 133; the testnet explorer search for
   "HSKSwap" is empty. **Decision:** TWAP is read from the live
   **mainnet** pools (read-only `eth_call`, no funds, no txs); the paper
   trades are recorded on the **testnet** contracts. The price data is
   live, not mocked — this is recorded here and in `agent/README.md`,
   and the demo must say so.
2. **WBTC pool TWAP works** — `observe([300,0])` returns data, so its
   observation cardinality is now ≥ 2. The research (§3) said it was 1
   and unreadable; someone raised it since. Correction recorded.
3. **Chainlink reads work off-chain** via mainnet RPC `eth_call`
   (ETH/USD $1,667.82, BTC/USD $60,263.69, HSK/USD $0.0792 at the time
   of the run). Feed ages at read time: ETH ~2.4h, BTC ~22h, HSK ~14.7h
   — all inside the 26h seatbelt limit, but BTC's feed is slow to update.
4. **Hyperliquid:** HSK is not listed (no HSK signal). ETH funding
   −0.0000028/8h, BTC funding −0.0000052/8h — essentially zero, so a
   funding-only rule would never fire today. The signal therefore uses
   the TWAP-vs-Chainlink spread, with funding only as a ±200 confidence
   modifier.
5. **Live prices at the run:** ETH TWAP $1,694.48 vs Chainlink $1,667.82
   (+159 bps); BTC TWAP $59,121.57 vs Chainlink $60,263.69 (−189 bps);
   HSK TWAP $0.079248 vs $0.079226 (+2 bps).

## Signal rule + guards (deterministic, documented in loop.py)

- Spread signal: TWAP above reference → SHORT, below → LONG.
  Confidence = 5500 + min(gapBps, 250)·10 ± 200 (Hyperliquid funding).
  Target = reference price; stop = entry ±1%; notional $25 paper.
- Guards: Chainlink age ≤ 26h; deviation ≤ 300 bps (seatbelt);
  gap ≥ 100 bps to fire; 300 s global cooldown; $50/day loss cap;
  reward/risk ≥ 1.5× (needs gap ≥ 150 bps with a 1% stop).
  Fee edge is inside the fire threshold: a ≥1% gap clears the 0.30%×2
  round-trip pool fee + gas.
- The vault's cooldown is **global** (one `lastFillAt`), so at most one
  fill opens per 5 minutes. **Decision:** asset order rotates each
  cycle (round-robin) so a fixed order cannot starve later assets.

## Live runs (testnet, all verified on-chain via cast)

**Cycle 1** (`runs/run-20261126-173341.json`, 17:34–17:35 UTC):
- Signal 0 — ETH SHORT, conf 6890, TWAP $1,694.48 / ref $1,667.82,
  dev 159 bps → PAPER_FILL. Tx `0x7ec524b2…` (record),
  `0x6cd81c8f…` (fill) → **position 0: ETH SHORT, entry $1,694.48,
  notional $24.925 (net of 0.30% fee), stop $1,711.42,
  target $1,667.82.**
- Signal 1 — BTC LONG, conf 7590, dev 189 bps → REJECTED (cooldown).
- Signal 2 — HSK, dev 2 bps → REJECTED (gap below fire threshold).

**Cycle 2** (17:42 UTC, rotation → BTC first):
- Signal 3 — BTC LONG, conf 7590, dev 189 bps → PAPER_FILL.
  Tx `0xf178101f…` (record), `0xfe0c0fb6…` (fill) → **position 1:
  BTC LONG, entry $59,121.57, notional $24.925, stop $58,530.35,
  target $60,263.69.**
- The loop then **crashed** on a spurious "nonce too low" error from
  the RPC — both txs had actually landed (see Bugs below). HSK/ETH
  were not evaluated in cycle 2.

**Verification run** (`runs/run-20261126-174530.json`, 17:45 UTC,
after the fixes): all 3 assets REJECTED — ETH + BTC on cooldown
(213 s / 234 s), HSK on gap. Both open positions listed as open with
their targets (the position-management fix working). Signals 4–6
on-chain. No new positions.

**On-chain totals now:** SignalRegistry `signalCount` = 7, GuardedVault
`positionCount` = 2 (both open, unrealised). No closes have triggered
yet (neither stop nor target hit).

## Bugs found live + fixed

1. **"Nonce too low" false error (cycle 2 crash).** Cause: the flaky
   RPC drops a `eth_sendRawTransaction` response after the tx was
   accepted; the retry re-sent the identical signed tx and the node
   answered "nonce too low: next nonce 8, tx nonce 7". Both txs had
   landed. Fix (`loop.py: send_tx`): the tx hash is computed up front;
   on any send failure the node is asked for that hash first — if the
   tx exists, the send is treated as success; only a genuinely absent
   tx is retried once. Sends are never blindly repeated.
2. **Position management skipped every position (cycle 1).** Cause:
   `eth_abi` decodes addresses lowercase, the config constants are
   checksummed mixed-case, so the token→symbol lookup missed.
   Fix: compare `.lower()` on both sides. Verified in the
   verification run (both positions listed with targets).
3. **Stale `now` in cooldown reason (cycle 1, BTC: "last fill −31s
   ago").** Cause: `now` was frozen at cycle start while earlier
   assets waited on tx receipts. Fix: `evaluate()` refreshes
   `int(time.time())` per asset. The decision was right; only the
   reason string was wrong.

## Other known behaviours

- The HSK testnet RPC and the egress proxy drop connections
  intermittently (HTTP 403 for the Python UA — fixed with a browser
  UA; `IncompleteRead` mid-body). Every HTTP call retries up to 5×.
- Hyperliquid's `metaAndAssetCtxs` response (~72 KB) was truncated by
  the proxy in the verification run after 5 tries; the loop degraded
  gracefully (no funding modifier, confidence base only, noted in the
  run log) and still recorded all signals. Funding is a ±200 modifier
  only, so the degradation is bounded.
- BTC Chainlink feed updates slowly (~22 h old at read time) — inside
  the 26 h limit, but worth watching; if it ever exceeds 26 h the
  seatbelt rejects BTC signals until it refreshes.

## Tests

- `forge test`: **27 passed, 0 failed** (no contract changes in day 2;
  re-run for the record).
- Live loop: 3 cycles run (1 dry-run + 2 live + 1 verification),
  7 signals + 2 fills verified on-chain via `cast call`.

## Next (day 3, 28 Nov)

1. Dashboard (positions, P&L, signal log, mandate controls), PerpWatch
   UI pattern; reads the on-chain log (signals 0–6 + positions 0–1
   are already live data to display).
2. Grading job: `gradeSignal` needs a horizon — not run yet; add a
   small grader that grades signals after their horizon passes
   (Brier score on-chain).
3. Keep the loop running periodically (e.g. a few cycles/day) so the
   on-chain record grows before the 30 Nov mainnet prep; watch the
   BTC Chainlink age and the Hyperliquid truncation.
4. Mainnet deploy (~30 Nov) still needs Tatang's separate approval +
   his HSK purchase — nothing here touches mainnet or real funds.
