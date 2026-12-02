# PerpWatch Signal Agent — HSK Chain Horizon, Track 1 (AI Agent Trading)

**LIVE ON HSK MAINNET since 28 Nov 2026.** SignalRegistry
`0x49C1205aEcDe88d2Cd0122e67C7681711776BC6b` / GuardedVault
`0xA82A47aa05a4990755E971C810Ecbe18EDc95B66` (chain 177, block 30,751,453,
deploy cost 0.944 HSK). As of the evening of 1 Dec 2026: 43 signals recorded
on-chain, 40 graded (16 won, 24 lost), mean Brier 0.2993; 7 paper positions
opened, 3 still open. Live dashboard:
https://omooii.github.io/PerpWatch-Dashboard/ — demo video:
https://youtu.be/p_FmEi2oEUc — deploy details in `MAINNET-DEPLOY.md`.

**Note for reviewers:** every figure in the submission (43 signals, 40 graded,
mean Brier 0.2993, positions, P&L) is from HSK **mainnet (chain 177) only**.
The testnet sections and DAY1–DAY3 docs below are the project's history —
testnet was used 26–27 Nov before the mainnet deploy on 28 Nov, and no
testnet numbers are claimed in the submission. The two contract addresses
are identical on testnet (chain 133) and mainnet (chain 177) because both
deploys came from the same wallet with the same nonces — check them on the
mainnet explorer (hsk.blockscout.com) for the submission record.

**Day 1 status (26 Nov 2026, historical):** contracts compile, 27/27 forge
tests pass. Testnet deploy was blocked on tHSK at the time (see DAY1.md);
the mainnet deploy above supersedes that. Nothing below is mocked.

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

**Mainnet deploy (chain 177) — DONE 28 Nov 2026**, see `MAINNET-DEPLOY.md`:
both contracts live at the addresses above, deploy cost 0.944 HSK, receipts
status 1, owner = the agent wallet. (The ±5 HSK gas budget was approved by
the builder before the deploy.)

## Testnet

- Chain ID: **133**, RPC: https://testnet.hskchain.net
- Explorer: https://testnet-explorer.hskchain.net
- Faucet (official): https://faucet.hsk.xyz — web form, needs a browser step
- Faucet (thirdweb): https://thirdweb.com/hashkey-chain-testnet/faucet —
  0.01 tHSK/day, needs Turnstile captcha + login

## Timeline

See `BUILD-PLAN.md` and `../research.md` §9. Deadline: **Thu 3 Dec 2026,
11:00 WIB**. **Submitted: Wed 2 Dec 2026 ~05:30 WIB — build
https://dorahacks.io/build/52873 (Track AI Agent Trading).** Winners announced Sun 6 Dec 2026.
