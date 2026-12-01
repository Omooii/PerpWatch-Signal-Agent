# PerpWatch Signal Agent — HSK Chain Horizon, Track 1 (AI Agent Trading)

**Status Day 1 (26 Nov 2026):** contracts compile, 27/27 forge tests pass.
Testnet deploy is **blocked on tHSK** — the task wallet holds 0 tHSK and both
faucets need a browser step (see DAY1.md). Nothing is deployed, nothing is
paid, nothing is submitted yet.

## Concept

An AI trading agent for HSKSwap whose signals come from two venues —
Hyperliquid public data (funding, open interest, liquidation clusters) and
HSKSwap TWAP — with every decision enforced by a guarded vault on HSK Chain.

**Honest pitch:** not "sustainable profit". HSKSwap is extremely thin
(DeFi TVL $1,227; Avow, the live precedent, admits it has not made money).
The pitch is **risk control + a calibrated, auditable track record**: an
on-chain mandate, permissionless stop-loss, Brier-graded signals, and
refusing trades that fail the fee check.

**Default mode: paper trading, $0 capital.** Fills are simulated at the
HSKSwap TWAP and recorded on-chain, net of the 0.30% pool fee. Live swaps
only if Tatang explicitly approves real USDT — not assumed.

## Contracts

| Contract | What it does |
|---|---|
| `src/SignalRegistry.sol` | On-chain log of every signal + decision, with Brier grading. The agent is the only writer; anyone can read and grade it. |
| `src/GuardedVault.sol` | Mandate-enforced paper-trading ledger: asset allow-list (WETH/WBTC/WHSK), notional cap, cooldown, daily-loss cap, 3% TWAP-deviation guard, min 1.5x reward/risk, permissionless stop-loss close. No live-swap function exists in v1. |

## Build / test

```shell
forge build
forge test        # 27 tests, all passing (26 Nov 2026)
```

## Deploy (testnet, chain 133)

```shell
# Set PRIVATE_KEY to your deploy wallet's private key (with the 0x prefix)
# before running. Never print it, never commit it. Use a task-only wallet —
# never a wallet whose seed may be compromised.
export PRIVATE_KEY="<your deploy wallet private key>"
forge script script/Deploy.s.sol --rpc-url hsk_testnet --broadcast
```

Dry-run (26 Nov): SignalRegistry → `0x49C1205aEcDe88d2Cd0122e67C7681711776BC6b`,
GuardedVault → `0xA82A47aa05a4990755E971C810Ecbe18EDc95B66`, est. total gas
2,454,819 (~0.0049 tHSK at ~2 gwei). One 0.01 tHSK faucet claim covers it.

**Mainnet deploy (chain 177) is a separate, later step** — only with Tatang's
explicit approval for the ±5 HSK gas budget (~30 Nov per the timeline).

## Testnet

- Chain ID: **133**, RPC: https://testnet.hskchain.net
- Explorer: https://testnet-explorer.hskchain.net
- Faucet (official): https://faucet.hsk.xyz — web form, needs a browser step
- Faucet (thirdweb): https://thirdweb.com/hashkey-chain-testnet/faucet —
  0.01 tHSK/day, needs Turnstile captcha + login

## Timeline

See `BUILD-PLAN.md` and `../research.md` §9. Deadline: **Thu 3 Dec 2026,
11:00 WIB**. Submit target: morning of 3 Dec (09:00 WIB).
