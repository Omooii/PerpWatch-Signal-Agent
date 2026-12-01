# PerpWatch Signal Agent — Build Plan (HSK Chain Horizon, Track 1)

**Status 28 Nov 2026 ~14:25 WIB — AGENT LIVE ON MAINNET.** Both contracts are
LIVE on HSK Chain mainnet (chain 177): SignalRegistry
`0x49C1…BC6b`, GuardedVault `0xA82A…B66` — see MAINNET-DEPLOY.md. Deploy
cost 0.9444541 HSK (balance 6.396 → 5.4515 HSK). The agent loop now runs
against mainnet with `--network mainnet` (see DAY4-MAINNET.md): first
live mainnet cycle recorded 3 signals on-chain (all REJECTED, gaps below
the 100 bps fire threshold), cost 0.2940898 HSK (balance 5.4515 →
5.1575 HSK). Testnet record is untouched (10 signals, 3 positions, 7
graded — mean Brier 3555.4, wins 2/7). Research is done
(`../research.md`, 25 Nov). Contracts are COMPILED, 27/27 forge tests
pass. Dashboard + grader still point at testnet — they need the same
--network treatment before the mainnet record can be graded/shown.
Nothing is submitted yet.

## What this is

- **Concept (research §8, Concept 1):** PerpWatch Signal Agent. Signals from
  Hyperliquid public data (funding, open interest, liquidation clusters) +
  HSKSwap TWAP; decisions enforced by a guarded vault on HSK Chain mainnet.
- **Honest pitch:** not "sustainable profit" — HSKSwap is extremely thin
  (DeFi TVL $1,227; pools trade every few hours; Avow, the live precedent,
  admits it has not made money). The pitch is **risk control + calibrated,
  auditable track record**: on-chain mandate, permissionless stop-loss,
  Brier-graded signals, and refusing trades that fail the fee check.
- **Default mode: paper trading, $0 capital.** Fills are simulated at the
  HSKSwap TWAP and recorded on-chain, net of the 0.30% pool fee. Live swaps
  only if Tatang explicitly approves real USDT — not assumed.

## Files in this slice

| File | What it is | Status |
|---|---|---|
| `src/SignalRegistry.sol` | On-chain log of every signal + decision, with Brier grading | COMPILED, 9 tests pass |
| `src/GuardedVault.sol` | Mandate-enforced paper-trading ledger (allow-list, notional cap, cooldown, daily-loss cap, 3% TWAP-deviation guard, min 1.5x reward/risk, permissionless stop-loss close) | COMPILED, 18 tests pass |
| `test/` | 27 forge tests total (both contracts) | ALL PASS (26 Nov 19:xx WIB) |
| `script/Deploy.s.sol` | Deploys registry then vault; deployer = task wallet (owner + agent day 1) | Validated by dry-run simulation on testnet (chain 133); broadcast pending tHSK |
| `agent/config.json` | Verified HSK mainnet addresses, mandate, costs, deadline | Ready — values from research |
| `agent/feeds.py` | Read-only feeds: Hyperliquid, HSKSwap TWAP, Chainlink | DONE (day 2) — TWAP read from mainnet pools (none on testnet) |
| `agent/loop.py` | Signal rule + guards + position management + tx signing | DONE (day 2) — 7 signals, 2 fills live on testnet |
| `agent/grader.py` | Brier grader: 24h horizon, historical TWAP, on-chain `gradeSignal` | DONE (day 3) — 7 signals graded on-chain, mean Brier 3555.4 |
| `agent/dashboard.py` | Read-only dashboard: terminal + static HTML + JSON snapshot | DONE (day 3) — verified with live data, 10 signals / 3 positions |
| `agent/dashboard/` | Generated dashboard snapshot (index.html + latest.json) | DONE (day 3) — committed |
| `agent/README.md` | How to run the loop | DONE (day 2) — updated day 3 (grader + dashboard) |
| `DAY1.md` | Day-1 record: build/test results, faucet blocker, dry-run numbers; deploy LIVE 19:43 WIB | — |
| `DAY2.md` | Day-2 record: agent core, live runs, bugs found + fixed | — |
| `DAY3.md` | Day-3 record: dashboard, grader, live grading results | — |
| `BUILD-PLAN.md` | This file | — |

**Deliberate limits of this slice:** no live-swap function exists in v1
(paper only); contracts are NOT yet deployed — the task wallet holds 0 tHSK
and both faucets need a browser step (see DAY1.md). Do not present these
contracts as live until the testnet deploy + verification is done.

## Step 1 — 26 Nov: make it real — DONE except the deploy

1. ✅ Foundry 1.9.0 available (`~/.foundry/bin`, not on default PATH —
   export it), `forge init` in this folder, contracts moved to `src/`,
   tests written: mandate rejections (over-notional, cooldown, daily-loss
   cap, >3% deviation, reward/risk < 1.5x), fee deduction on open + close,
   permissionless stop-loss close by a stranger, Brier grading math.
2. ✅ `forge build` + `forge test` pass: **27/27 green.** Two fixes along
   the way: `openPaperFill` struct literal → field-by-field storage writes
   (stack too deep), then `via_ir = true` in foundry.toml (8 params +
   locals still exceeded the 16-slot stack). Gas is re-measured before the
   mainnet deploy.
3. ✅ Testnet tHSK + deploy — **DONE 26 Nov 19:43 WIB** (see DAY1.md):
   0.1 tHSK claimed via browser, both contracts deployed + verified
   on the testnet explorer.
4. ✅ Agent core (day 2, 27 Nov): Hyperliquid feed + TWAP reader +
   Chainlink seatbelt + deterministic guards, paper loop on testnet —
   **DONE, see DAY2.md** (7 signals, 2 fills live; 3 bugs found + fixed).

## Decisions Tatang still has to make (nothing moves without these)

1. **±5 HSK (±$0.40) for mainnet gas** — deploy + setup + test txs.
   Measured live 25 Nov: small contract 0.2274 HSK ($0.018), medium vault
   ~0.66 HSK ($0.05). Tatang planned a $15 HSK buffer — far more than
   needed; only ~5 HSK needs to reach the task wallet.
2. **How the HSK gets there (his phone step):** buy on an exchange that
   supports withdrawal via the HSK Chain network (NOT ERC-20 only) and
   withdraw to the task wallet `0x0f9C24dF885e525586dC3290255847F16a467adA`
   (chain 177). Never to the main wallet 0xDB80… (seed considered leaked).
   Check withdrawal-network support in the exchange app before buying.
   Bridge route: official HashKey Bridge URL was NOT found — do not use
   an unverified bridge URL.
3. **Real USDT test funds: default NO.** $5–10 USDT for live swaps only
   if he explicitly approves later. Paper trading is the demo.
4. **Concept confirmation:** research recommends Concept 1; Tatang chose
   HSK + this concept on 25 Nov — confirm once more before mainnet deploy.

## Day-by-day plan (from research §9)

| Day | Focus | Output |
|---|---|---|
| Wed 26 Nov (today) | Setup: repo, Foundry, contract drafts, testnet deploy | Contracts on testnet |
| Thu 27 Nov | Agent core: Hyperliquid feed + TWAP + Chainlink seatbelt + guards; paper loop on testnet. *Evening: Polyester Checkpoint 2 snapshot 20:00 WIB — HSK work in daytime.* | Agent signals + records on testnet |
| Fri 28 Nov | Dashboard (positions, P&L, signal log, mandate controls), PerpWatch UI pattern | End-to-end demo on testnet |
| Sat 29 Nov | Full testnet rehearsal; fix bugs; video script | Stable system on testnet |
| Sun 30 Nov | Mainnet prep: Tatang's approval for ±5 HSK; deploy to mainnet, verify on BlockScout | Contracts live on mainnet |
| Mon 1 Dec | Mainnet live run (paper mode); record ±90s demo video; submit text + README | Video + submit materials |
| Tue 2 Dec | Buffer/fixes; finalise video; public repo + DoraHacks draft | Ready to submit |
| **Wed 3 Dec morning** | **SUBMIT before 11:00 WIB (target 09:00)** | Submitted |
| Wed 3 Dec evening | Demo Day Even Realities 17:00–21:00 WIB (PerpWatch) — no HSK work then | — |
| Fri 4 Dec | HSK demo-slot schedule announced | — |
| Sat 5 Dec | HSK Demo Day, Seoul (online if selected) | — |
| Sun 6 Dec | Winners announced | — |

## Risks (from research §8 — carried forward, not hidden)

1. Thin pools: TWAP fills can look good on paper but real fills suffer
   huge slippage. Mitigation: show slippage/fees as costs in the demo,
   small sizes, sell risk control not profit.
2. Hyperliquid signal → HSKSwap spot is cross-venue correlation, not pure
   arbitrage — signals can be wrong. Mitigation: deterministic guards,
   Brier grading, daily-loss cap.
3. Time: 7 days with the Even Realities Demo Day on deadline day.
   Mitigation: submit the morning of 3 Dec, never the evening.

## Sources

- `../research.md` (25 Nov 2026) — rules, costs, addresses, Avow precedent.
- DoraHacks: https://dorahacks.io/hackathon/hskchainseoul/detail
- Prize: 12,000 USDT total; Track 1: 1st 3,000 / 2nd 2,000 / 3rd 1,000 USDT.
