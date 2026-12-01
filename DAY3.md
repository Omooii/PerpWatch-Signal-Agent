# Day 3 — 28 Nov 2026 (HSK Chain Horizon, Track 1)

**Repo:** `~/workspace/hackathons/hsk/perpwatch-signal-agent/`
**Deadline submit:** Thu 3 Dec 2026, 11:00 WIB.
**Status end of day 3:** dashboard + Brier grader built and verified
with real data. **10 signals recorded on-chain, 3 paper fills open,
7 signals Brier-graded on-chain (mean Brier 3555.4, wins 2/7).**
**27/27 forge tests still pass.** Spent today: ~0.00147 tHSK
(wallet 0.096297 → 0.094829 tHSK). $0 real money. Mainnet untouched.
No contract changes in day 3.

## What was built

### 1. Grader — `agent/grader.py`
Grades recorded signals on-chain via `SignalRegistry.gradeSignal`
(testnet only, task-wallet key, same handling as `loop.py`).

**Grading rule (deterministic, judge-recomputable):**
- **Horizon: 24h** after the signal's on-chain timestamp. Rationale:
  the signal is a mean-reversion bet (thin pool price reverts toward
  the Chainlink reference); 24h gives the thin pools time to trade
  toward it. `config.json` said "horizon set per signal" — fixing it
  at 24h for every signal IS that choice, recorded here.
- **Horizon price: the 5-min TWAP ending exactly at the horizon**,
  from the SAME mainnet pool the entry TWAP came from, via Uniswap v3
  `observe([end+300, end])` — a historical TWAP, not the current
  price. This worked for all 7 signals (pool observation history
  reaches back ~33h).
- **Won (direction test):** LONG wins iff horizon price > entry TWAP;
  SHORT wins iff horizon price < entry TWAP. Matches the contract's
  "did the signal direction pay off at horizon?".
- **Brier is computed on-chain** by `gradeSignal` from the recorded
  confidence; the grader recomputes it locally and cross-checks the
  stored value after each tx (all 7 matched).
- **Mean reversion is recorded as context only** (off-chain log):
  whether |horizon − ref| < |twap − ref|. A signal can win on
  direction while the pool stays away from the reference.
- **Every signal is graded, rejections included** — a log that only
  grades fills is worthless. Already-graded signals are skipped
  (idempotent); signals whose horizon has not passed report `not_due`.
- **Fallback (honest, not silent):** if the pool's observation
  history does not reach the horizon (`observe()` reverts), the grader
  uses the current 5-min TWAP and records `fallback: true` +
  `horizon_actual=now`. A fallback grade is a grade at a longer
  horizon, never a fake 24h grade. (Not needed today — fallback was
  false for all 7.)
- `--dry-run` reports without sending txs; `--ids 0,3` grades a subset;
  `--horizon-hours` overrides the horizon. Logs in `agent/grades/`
  (gitignored).

### 2. Dashboard — `agent/dashboard.py` (+ `agent/dashboard/`)
**Read-only: no key, no signing, no transactions** — only `eth_call`
reads + the public feeds. Outputs a terminal summary, a static
self-contained page `dashboard/index.html` (6,453 B, no network
requests when viewed) and a machine-readable `dashboard/latest.json`.

Shows: open positions with live running P&L (mark-to-market at the
current 5-min TWAP, net of the 0.30% exit fee — the same formula
`closePaperFill` uses, so the number equals what a close would
realise), closed positions with realised P&L, the full signal log
(fills AND rejections) with Brier grades, the mandate as enforced
on-chain + cooldown/daily-loss state, and the track record. A failed
feed shows as unavailable, never as a stale or invented number. The
page carries the data-honesty note: TWAPs are read live from the
mainnet pools (read-only) because the pools do not exist on testnet;
the paper trades are recorded on the testnet contracts. The mandate
panel shows the owner-only `setMandate` command for reference — the
dashboard never sends transactions.

## Live grading results (28 Nov, 7 signals, 24h horizon)

| id | Asset | Decision | Conf | Entry TWAP | Horizon TWAP | Ref | Won | Brier |
|----|-------|----------|------|------------|--------------|-----|-----|-------|
| 0 | ETH | PAPER_FILL | 6890 | $1,694.48 | $1,670.42 | $1,667.82 | ✅ | 967 |
| 1 | BTC | REJECTED | 7590 | $59,121.57 | $59,115.66 | $60,263.69 | ❌ | 5760 |
| 2 | HSK | REJECTED | 5520 | $0.079248 | $0.079351 | $0.079226 | ❌ | 3047 |
| 3 | BTC | PAPER_FILL | 7590 | $59,121.57 | $59,115.66 | $60,263.69 | ❌ | 5760 |
| 4 | ETH | REJECTED | 7090 | $1,694.48 | $1,670.42 | $1,667.82 | ✅ | 846 |
| 5 | BTC | REJECTED | 7390 | $59,121.57 | $59,115.66 | $60,263.69 | ❌ | 5461 |
| 6 | HSK | REJECTED | 5520 | $0.079248 | $0.079351 | $0.079226 | ❌ | 3047 |

**Mean Brier 3555.4, direction wins 2/7.** Grade txs (verified
on-chain via `cast call outcomes(i)`, all stored Brier values match):
`0x78dc3b66…`, `0xe244eba2…`, `0x3cbebd00…`, `0x6a93b267…`,
`0xda057cee…`, `0x629c41a2…`, `0x0d60d937…`. Cost: 0.000679 tHSK
for 7 grades (~0.000097 each).

**What the grades say (honest read):**
- ETH shorts WON — the pool reverted 159 bps → 15 bps toward the
  reference in 24h. Mean reversion worked; Brier 846–967 (good).
- BTC longs LOST — the pool price barely moved in 24h ($59,121.57 →
  $59,115.66), still ~190 bps below the reference. High confidence
  (7590) + wrong direction = Brier 5760, heavily penalised, exactly
  as Brier scoring should punish overconfidence.
- HSK shorts LOST on a 2 bps move the wrong way ($0.079248 →
  $0.079351). Tiny gaps are noise; Brier 3047.

## Loop cycle today (09:41 WIB, `runs/run-20261128-023646.json`)

Signals 7–9 recorded (signalCount 7 → 10):
- **Signal 7 — ETH REJECTED** (gap 64 bps < 100). TWAP $1,670.42,
  Chainlink ref now $1,659.76 (the ref moved down from $1,667.82).
- **Signal 8 — BTC PAPER_FILL → position 2**: BTC LONG, entry
  $59,115.66, stop $58,524.50, target $60,476.88 (new Chainlink ref).
  Gap 225 bps, rr 2.30x. Txs `0x2d544b92…` (record),
  `0x6ca0210e…` (fill).
- **Signal 9 — HSK REJECTED** (gap 57 bps < 100).
- Hyperliquid worked this cycle (no truncation): ETH funding
  +0.00001250/8h (agrees with SHORT), BTC +0.00000648/8h
  (disagrees with LONG, −200 confidence).
- Position management: no closes. Position 0 (ETH SHORT) is 15 bps
  from its take-profit target ($1,670.42 vs $1,667.82) — the next
  cycle may close it.

## Positions now (dashboard, 09:40 WIB — verified on-chain)

| # | Asset | Dir | Entry | Live TWAP | Target | Running P&L (net) |
|---|-------|-----|-------|-----------|--------|-------------------|
| 0 | ETH | SHORT | $1,694.48 | $1,670.42 | $1,667.82 | **+$0.2791** |
| 1 | BTC | LONG | $59,121.57 | $59,115.66 | $60,263.69 | −$0.0773 |
| 2 | BTC | LONG | $59,115.66 | $59,115.66 | $60,476.88 | −$0.0748 (entry fee only) |

**Total running P&L (paper, net of fees): +$0.1271 USDT.**
3 open, 0 closed. Mandate unchanged ($100 max notional, $50/day
loss cap, 1.5x min rr, 300s cooldown, live swaps OFF). Daily loss
today $0. Wallet 0.094829 tHSK (~100+ more cycles at current burn).

## Bugs found live + fixed

1. **Dashboard died on the flaky testnet RPC.** First re-run after
   the loop cycle failed with `eth_call failed after 5 tries: Remote
   end closed connection without response` — the RPC dropped the
   connection mid-read. Fix (`dashboard.py: read_all`): the whole
   on-chain read is retried up to 3 times (5s + backoff) before
   giving up. Re-run succeeded. (Same flakiness documented in Day 2
   for the loop; the dashboard now has the same class of defence at
   its own level.)

## Observations (facts, not claims)

- **The pools barely moved in ~9h.** The current TWAPs (ETH
  $1,670.42, BTC $59,115.66) are identical to the 24h-horizon TWAPs
  — no trades in the thin pools for hours, so the tick did not
  change. This is why the historical `observe()` worked, and it is
  also the honest thin-liquidity story for the demo.
- **BTC Chainlink feed refreshed** (age 22h → 10h; ref $60,263.69 →
  $60,476.88). **HSK Chainlink age is 23.8h** — approaching the 26h
  seatbelt limit; if it crosses, HSK signals are rejected until it
  refreshes. Watch item for day 4.
- **Two BTC LONGs at nearly the same entry** (positions 1 + 2) with
  different targets ($60,263.69 vs $60,476.88) because the Chainlink
  ref moved between fills. The system is deterministic — it has no
  "don't double down on a losing signal" rule, and adding one by hand
  would make the record unauditable. Noted here, not hidden.
- Grader dry-run after the cycle correctly reports signals 7–9 as
  `not_due` (~24h) and 0–6 as `already_graded` — idempotency works.

## Tests

- `forge test`: **27 passed, 0 failed** (run twice today — before
  building and at the end; no contract changes in day 3).
- Grader: dry-run → live (7/7 graded, stored Brier cross-checked
  against `cast call outcomes(i)`).
- Dashboard: terminal + HTML + JSON all generated from the same live
  snapshot; HTML verified self-contained (no external refs except the
  explorer link), all 10 signals + 3 positions present with correct
  values (mean Brier 3555.4, P&L +0.1271, Brier 967/846/5760/5461/
  3047 visible).

## Files created / changed (day 3)

- Created: `agent/grader.py`, `agent/dashboard.py`,
  `agent/dashboard/index.html`, `agent/dashboard/latest.json`,
  `agent/grades/grade-20261128-023040.json` (dry-run),
  `grade-20261128-023133.json` (live), `grade-20261128-024237.json`
  (dry-run, post-cycle), `DAY3.md`.
- Changed: `agent/README.md` (grader + dashboard docs),
  `BUILD-PLAN.md` (day-3 status + file table), `.gitignore`
  (added `agent/grades/`).
- Run log: `agent/runs/run-20261128-023646.json` (today's cycle).

## Next (day 4, 29 Nov)

1. Full testnet rehearsal; video script.
2. Keep the loop running a few cycles/day so the record grows;
   grade signals 7–9 when due (~29 Nov 09:41 WIB).
3. Watch the HSK Chainlink age (near the 26h seatbelt limit) and
   the ETH take-profit (position 0 is 15 bps from target).
4. Mainnet deploy (~30 Nov) still needs Tatang's separate approval +
   his HSK purchase — nothing here touches mainnet or real funds.
