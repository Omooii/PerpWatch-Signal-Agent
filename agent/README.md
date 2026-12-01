# PerpWatch Signal Agent — off-chain loop (Day 2)

Paper-trading loop for HSK Chain Horizon, Track 1. Reads live data,
decides under deterministic guards, records every evaluation on-chain
(SignalRegistry) and opens paper fills (GuardedVault) on **HSK testnet
(chain 133, default) or HSK mainnet (chain 177, `--network mainnet`)**.
No live swaps, no real funds on either chain. Mainnet support added
28 Nov 2026 (Day 4, see `../DAY4-MAINNET.md`): mainnet runs use a
separate state file (`state-mainnet.json`) and run logs (`runs-mainnet/`)
and never touch the testnet state.

## How it works

- **Signal:** cross-venue spread — HSKSwap 5-min TWAP vs the Chainlink
  reference price. TWAP above reference → SHORT; below → LONG.
  Confidence = 5500 + min(gapBps, 250)·10, ±200 from the Hyperliquid
  funding sign (no Hyperliquid market for HSK). Target = reference price,
  stop = entry ±1%, notional $25 paper.
- **Guards (off-chain mirror of the on-chain mandate):** Chainlink age
  ≤ 26h; deviation ≤ 3% (seatbelt); gap ≥ 1% to fire; 300s global
  cooldown; $50/day loss cap; reward/risk ≥ 1.5x (needs gap ≥ 1.5%
  with a 1% stop). The vault re-checks on `openPaperFill`.
- **Feeds (all read-only, no keys):** Hyperliquid public API
  (funding/OI/mark); HSKSwap pools + Chainlink feeds on **HSK mainnet**
  (read-only `eth_call` — the pools do not exist on testnet, see
  `../DAY2.md`); SignalRegistry/GuardedVault on testnet.
- **Positions:** each cycle checks open paper positions against the live
  TWAP and closes them on-chain on stop-loss / take-profit. The target
  price is kept in `state.json` (the vault does not store it).

## Run

```sh
cd ~/workspace/hackathons/hsk/perpwatch-signal-agent/agent
.venv/bin/python loop.py --once            # one cycle, testnet (default)
.venv/bin/python loop.py --network mainnet --dry-run --once  # mainnet dry-run, no txs
.venv/bin/python loop.py --network mainnet --once            # one live mainnet cycle
.venv/bin/python loop.py --dry-run --once  # reads + guards, no writes
.venv/bin/python loop.py --loop 6 --interval 360   # 6 cycles, 6 min apart
.venv/bin/python loop.py --assets BTC,HSK --once  # subset of assets
.venv/bin/python dashboard.py             # regenerate dashboard (HTML + JSON)
.venv/bin/python grader.py --dry-run      # what would be graded, no txs
.venv/bin/python grader.py                # grade due signals on-chain
```

- `dashboard.py` and `grader.py` still point at testnet — they need the
  same `--network` treatment before the mainnet record can be graded or
  shown (see `../DAY4-MAINNET.md`).

- The venv (`.venv/`, `eth-account` + `eth_abi`) is local to this folder.
- The task-wallet key is read from `~/workspace/wallets/evm-task/keypair.json`
  (mode 600) into memory only — never printed, logged, or written anywhere.
- The loop refuses to run if the RPC chain is not the selected network's
  chain (133 testnet / 177 mainnet).
- Run logs: `runs/run-<UTC-timestamp>.json` (testnet) or
  `runs-mainnet/run-<UTC-timestamp>.json` (mainnet) — one file per
  invocation, all cycles inside. Runtime state: `state.json` (testnet)
  or `state-mainnet.json` (mainnet) — open-position targets.

## Files

| File | What it is |
|---|---|
| `feeds.py` | Read-only data layer: Hyperliquid, pool TWAP (`observe`), Chainlink |
| `loop.py` | Signal rule, guards, position management, tx signing/sending |
| `grader.py` | Brier grader: 24h horizon, historical TWAP via `observe()`, on-chain `gradeSignal` (Day 3) |
| `dashboard.py` | Read-only dashboard generator: terminal summary + `dashboard/index.html` + `dashboard/latest.json` (Day 3) |
| `dashboard/` | Generated dashboard snapshot (committed; regenerate with `dashboard.py`) |
| `grades/` | Grade logs (gitignored) |
| `config.json` | Addresses, mandate, costs, deadline (from the research) |
| `runs/` | Run logs (gitignored) |
| `state.json` | Open-position targets (gitignored) |
| `state-mainnet.json` | Open-position targets, mainnet only (gitignored) |
| `runs-mainnet/` | Mainnet run logs (gitignored) |

## Grader (Day 3)

- **Horizon: 24h** after the signal's on-chain timestamp. The horizon
  price is the 5-min TWAP *ending at the horizon*, read from the same
  mainnet pool via `observe([end+300, end])` — a historical TWAP, not
  the current price.
- **Won:** LONG wins iff horizon price > entry TWAP; SHORT wins iff
  horizon price < entry TWAP. The Brier score is computed on-chain by
  `gradeSignal` from the recorded confidence; the grader recomputes it
  locally and cross-checks the stored value after each tx.
- **Every** recorded signal is graded, rejections included; already
  graded signals are skipped (idempotent). Signals whose horizon has
  not passed are reported as `not_due`.
- **Fallback:** if the pool's observation history does not reach back
  to the horizon (`observe()` reverts — thin pools), the grader uses
  the current 5-min TWAP and records `fallback: true` + the actual
  horizon in the grade log. A fallback grade is a grade at a longer
  horizon, never a fake 24h grade.
- First live run (28 Nov): 7 signals graded, mean Brier 3555.4,
  wins 2/7 — ETH shorts won (pool reverted 159→15 bps toward the
  reference), BTC longs lost (price barely moved in 24h), HSK shorts
  lost on a 2 bps move. See `../DAY3.md`.

## Dashboard (Day 3)

- `dashboard.py` is **read-only** (no key, no txs): it reads the
  contracts on testnet + live TWAP/Chainlink from the mainnet pools
  and writes `dashboard/index.html` (static, self-contained, no
  network requests when viewed) + `dashboard/latest.json`.
- Shows open positions with live running P&L (same formula as
  `closePaperFill`, net of the 0.30% exit fee), closed positions with
  realised P&L, the full signal log with Brier grades, the mandate +
  cooldown/daily-loss state, and the track record. A failed feed shows
  as unavailable, never as a stale or invented number.
- The page carries the data-honesty note: TWAPs are read live from
  the mainnet pools (read-only) because the pools do not exist on
  testnet; the paper trades are recorded on the testnet contracts.

## Known behaviours (all in `../DAY2.md`)

- The HSK testnet RPC and the egress proxy drop connections sometimes;
  every HTTP call retries (up to 5×). A send whose response is lost is
  never blindly re-sent — the tx is looked up by hash first.
- Hyperliquid's `metaAndAssetCtxs` response (~72 KB) is occasionally
  truncated by the proxy; the loop then runs without the funding
  modifier (confidence base only) and records that in the run log.
- The vault's cooldown is global (one `lastFillAt` for all assets), so
  at most one fill opens per 5 minutes; asset order rotates each cycle
  so no asset starves the others.
