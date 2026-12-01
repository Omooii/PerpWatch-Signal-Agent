# Day 4 — 28 Nov 2026: Agent switched to mainnet, first live mainnet cycle

**Repo:** `~/workspace/hackathons/hsk/perpwatch-signal-agent/`
**Deadline submit:** Thu 3 Dec 2026, 11:00 WIB.
**Status end of day 4:** the agent loop now runs against the MAINNET
contracts (chain 177) with `--network mainnet`. Two live mainnet
cycles recorded **6 signals on-chain** (all REJECTED — gaps below the
100 bps fire threshold, no fill). Cycle 2 (~14:30 WIB) used Tatang's
fixed per-asset directions (ETH LONG, BTC LONG, HSK SHORT). Total
mainnet cost so far **0.5796201681778335 HSK** (balance 5.4515 →
4.8719 HSK). Testnet state untouched (md5 verified).
**27/27 forge tests still pass** (no contract changes — loop.py only).

## What changed (code)

### `agent/loop.py` — `--network` flag (only file changed)
- New `--network {testnet,mainnet}` argument (default `testnet` —
  existing behaviour unchanged).
- `Agent.__init__(dry_run, network)`: selects the RPC
  (testnet/mainnet), the expected chain id (133/177), and the state
  path (`state.json` / `state-mainnet.json`). **The chain guard is
  KEPT**: it verifies the selected RPC actually returns the expected
  chain id and refuses anything else — a wrong RPC or any chain other
  than 133/177 is still rejected.
- All on-chain reads/writes (`vault_u256`, `mandate`,
  `open_positions`, `send_tx`, `wait_receipt`) now use `self.rpc_url`
  instead of the hardcoded TESTNET_RPC; `send_tx` signs with
  `self.expected_chain_id`.
- `load_state`/`save_state` take a path argument; `evaluate()` and
  `manage_positions()` use `agent.state_path`.
- Run logs go to `runs/` (testnet) or `runs-mainnet/` (mainnet); the
  log JSON now records `"network"` + the verified `"chain"` id.
- Contract addresses are IDENTICAL on both chains (same deployer +
  same nonces), so no address change was needed.
- `feeds.py` needed NO change: pool TWAP + Chainlink are already read
  from the mainnet pools (read-only).
- `.gitignore`: added `agent/runs-mainnet/` + `agent/state-mainnet.json`.

### How to run
```sh
cd ~/workspace/hackathons/hsk/perpwatch-signal-agent/agent
.venv/bin/python loop.py --network mainnet --dry-run --once  # reads + guards, no txs
.venv/bin/python loop.py --network mainnet --once            # one live mainnet cycle
.venv/bin/python loop.py --once                              # testnet (default, unchanged)
```
No daemon/loop is running — cycles are one-shot, on demand.

## First live mainnet cycle (28 Nov 2026 ~14:20 WIB, `runs-mainnet/run-20261128-071923.json`)

| id | Asset | Dir | Conf | TWAP | Chainlink ref | Gap | Decision | Tx |
|----|-------|-----|------|------|---------------|-----|----------|----|
| 0 | ETH | SHORT | 6340 | $1,670.42 | $1,659.76 | 64 bps | REJECTED | `0x677bc4b5…` |
| 1 | BTC | LONG | 5950 | $59,115.66 | $59,263.98 | 25 bps | REJECTED | `0x7f4bd619…` |
| 2 | HSK | LONG | 6180 | $0.079383 | $0.079928 | 68 bps | REJECTED | `0xc10dcb5f…` |

- All three gaps below the 100 bps fire threshold → no fill, no
  position opened (positionCount stays 0). This is the guards working
  as designed, not a failure.
- Feeds all fresh: Chainlink ages ETH 16.4h, BTC 10 min, HSK 4.5h
  (the HSK feed REFRESHED — it was 23.8h at the 09:41 testnet cycle,
  near the 26h seatbelt limit).
- Hyperliquid worked: ETH funding +0.00000270/8h agrees with SHORT,
  BTC −0.00000405/8h agrees with LONG.
- Verified on-chain independently (`cast call signals(i)`): all three
  stored signals match the run log exactly (asset, direction,
  confidence, TWAP, ref, deviation, decision 0 = REJECTED, reason
  string). signalCount 0 → 3. Timestamps 1795850377 / 0401 / 0425.
- Receipts: all status 1, blocks 30,751,621 / 30,751,633 / 30,751,645,
  effective gas price 500,001,000,000 wei (~500 gwei).
- Dry-run first (`--dry-run`, `runs-mainnet/run-20261128-071854.json`)
  predicted the same 3 rejections with the same gaps — dry-run and
  live agree.

## Cost (exact, verified)

- Balance before: 5.451545878443642165 HSK; after:
  5.157456036655503079 HSK.
- Spent: **0.2940898417881391 HSK** = L2 gas 588,135 ×
  500,001,000,000 wei (0.294068088135) + OP Stack L1 data fees
  0.000021753653139086 — matches the balance drop exactly.
- Per-signal cost ~0.098 HSK at current gas. Remaining 5.1575 HSK ≈
  50+ record-only cycles, or ~17 cycles if each also opens a fill
  (a fill tx is heavier). No top-up needed before submission.

## Separation proof (testnet untouched)

- `agent/state.json` md5 unchanged before/after:
  `761fad123d63ca6fde1b3c86f74d3363` (3 testnet positions intact).
- `agent/state-mainnet.json` was NOT created (no mainnet fill → no
  target to store).
- Testnet contracts untouched: still 10 signals / 3 positions on
  chain 133.

## Schedule ahead (revised — mainnet came 2 days early)

- The plan had the mainnet deploy on Sun 30 Nov; Tatang funded
  mainnet + approved on Sat 28 Nov, so deploy + first agent cycle
  both landed 28 Nov.
- Next: run a few mainnet cycles/day so the mainnet record grows
  (each cycle ~0.1–0.3 HSK); grade mainnet signals 0–2 when due
  (~29 Nov 14:20 WIB, 24h horizon) — `grader.py` still points at
  testnet and needs the same `--network` treatment before grading
  mainnet.
- Dashboard still reads testnet — needs the same `--network`
  treatment to show the mainnet record (or a mainnet mode).
- Demo video: record against the mainnet deployment (1 Dec per plan,
  or earlier).
- Submit by Thu 3 Dec 11:00 WIB (target 09:00).

## Files created / changed (day 4)

- Changed: `agent/loop.py` (`--network` flag), `.gitignore` (2 lines),
  `agent/README.md` (mainnet section), `BUILD-PLAN.md` (status),
  `MAINNET-DEPLOY.md` (agent step marked done).
- Created: `DAY4-MAINNET.md`,
  `agent/runs-mainnet/run-20261128-071854.json` (dry-run),
  `agent/runs-mainnet/run-20261128-071923.json` (live).
- Not created: `agent/state-mainnet.json` (no fill yet).

## Fixed directions — Tatang's per-asset override (28 Nov 2026, ~14:30 WIB)

Tatang chose option 2 ("aturan tetap"): direction is now FIXED per asset
from his market view — **ETH LONG, BTC LONG, HSK SHORT** — instead of
being derived from the TWAP-vs-Chainlink gap sign.

### Rule change (old vs new)
- OLD (Day 2–4, mean reversion): `is_long = twap < ref` — pool cheap vs
  reference → LONG, pool expensive → SHORT.
- NEW: `FIXED_DIRECTION = {"ETH": True, "BTC": True, "HSK": False}` in
  `agent/loop.py` — direction is fixed per asset regardless of the gap
  sign. The gap is STILL used for the fire (≥100 bps) / fill (≥150 bps)
  thresholds and for confidence (unchanged). Thresholds, confidence,
  guards, stop/target logic: all unchanged.
- This is a manual override from Tatang's market view, NOT a
  gap-derived rule — the three fixed directions do not follow one
  pattern from the gap sign.

### Known consequence (documented honestly)
With fixed directions, a fill can open with the take-profit target on
the "wrong" side of entry when the gap sign opposes the fixed
direction (e.g. ETH LONG while TWAP sits above the reference: target
= reference is below entry). `manage_positions()` would then close it
as take-profit on the next check, since the live price is already
above the target. The 1% stop still protects the downside. No other
logic was changed (per Tatang's instruction); this is a consequence
of the override to watch if a fill ever opens against the gap.

### Second live mainnet cycle (28 Nov 2026 ~14:30 WIB, `runs-mainnet/run-20261128-072958.json`)

| id | Asset | Dir | Conf | TWAP | Chainlink ref | Gap | Decision | Tx |
|----|-------|-----|------|------|---------------|-----|----------|----|
| 3 | ETH | LONG | 5940 | $1,670.42 | $1,659.76 | 64 bps | REJECTED | `0x843a66f5…` |
| 4 | BTC | LONG | 5950 | $59,115.66 | $59,263.98 | 25 bps | REJECTED | `0x728dc791…` |
| 5 | HSK | SHORT | 6180 | $0.079383 | $0.079928 | 68 bps | REJECTED | `0xbce308ce…` |

- Dry-run first (`runs-mainnet/run-20261128-072936.json`) predicted the
  same 3 rejections with the same directions — dry-run and live agree.
- All three gaps below the 100 bps fire threshold → no fill, no
  position opened (positionCount stays 0). Expected: the point of this
  cycle was to verify the DIRECTIONS record correctly, not to fill.
- ETH confidence 5940 (was 6340 in cycle 1): funding +0.00000270/8h
  now "disagrees" with LONG (−200) — the funding modifier follows the
  new direction automatically, logic unchanged.
- Verified on-chain independently (`cast call signals(i)`): all three
  stored signals match the run log exactly (asset, isLong, confidence,
  TWAP, ref, deviation, decision 0 = REJECTED, reason string).
  signalCount 3 → 6. Timestamps 1795851009 / 1033 / 1055.
- Receipts: all status 1, blocks 30,751,937 / 30,751,949 / 30,751,960,
  gas used 190,341 / 190,377 / 190,317, effective gas price ~500 gwei.

### Cost (exact, verified)
- Balance before: 5.157456036655503 HSK; after:
  4.871925710265809 HSK.
- Spent: **0.285530326389694 HSK** = L2 gas 571,035 ×
  500,001,000,000 wei (0.285518071035) + OP Stack L1 data fees
  0.000012255355 — matches the balance drop exactly.
- Per-signal cost ~0.095 HSK. Remaining 4.8719 HSK ≈ 50+ record-only
  cycles. No top-up needed before submission.

### Separation proof (testnet untouched)
- `agent/state.json` md5 unchanged: `761fad123d63ca6fde1b3c86f74d3363`.
- `agent/state-mainnet.json` NOT created (no mainnet fill → no target
  to store).

## Dashboard + grader moved to mainnet (28 Nov 2026, ~17:55 WIB — research run)

- `agent/dashboard.py`: new `--network {testnet,mainnet}` (default
  testnet, unchanged). Mainnet mode reads chain 177 via MAINNET_RPC,
  writes to `agent/dashboard-mainnet/` (testnet still goes to
  `agent/dashboard/`), shows the BlockScout explorer
  https://hsk.blockscout.com (verified against docs.hskchain.net),
  and reads targets from `state-mainnet.json`. Data note now says
  MAINNET contracts in mainnet mode.
- `agent/grader.py`: new `--network {testnet,mainnet}` (default
  testnet). Live grading on mainnet still needs the task-wallet key
  (same handling as loop.py) and spends gas — run `--dry-run` first.
- Verification in the research sandbox: `py_compile` OK for both;
  offline mock tests passed (`/tmp/test_dash_mainnet.py`,
  `/tmp/test_grader_mainnet.py`) — mainnet snapshot reads chain 177 /
  6 signals / BlockScout link; grader dry-run reports all 6 mainnet
  signals not_due (due ~29 Nov 14:20 WIB), 0 graded, reads hit the
  mainnet RPC only. LIVE run NOT verified here: the sandbox blocks
  direct RPC egress (mainnet RPC 403, testnet RPC timeout), so the
  first live `dashboard.py --network mainnet` + `grader.py --network
  mainnet --dry-run` must be re-run from the main agent before the
  19:00 WIB cycle report / before grading on 29 Nov.
- Still open (needs Tatang's decision): publish the dashboard to
  GitHub Pages so he can view it from his phone — offered, not decided.
  The repo is local-only (no git remote yet), so publishing means
  creating a repo + Pages, not just a push.
