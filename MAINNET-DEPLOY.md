# Mainnet Deploy — 28 Nov 2026 (HSK Chain Horizon, Track 1)

**Repo:** `~/workspace/hackathons/hsk/perpwatch-signal-agent/`
**Deploy time:** Sat 28 Nov 2026 ~14:14 WIB (07:14 UTC), verified 14:15 WIB.
**Approval:** Tatang filled the task wallet with HSK on mainnet and said
"jalankan yang serius" (run the serious/mainnet version) — explicit
approval for the mainnet deploy.
**Deployer (owner + agent):** task wallet
`0x0f9C24dF885e525586dC3290255847F16a467adA` (nonce 0 → 2).

## Contracts LIVE on HSK Chain mainnet (chain 177)

| Contract | Address | Deploy tx | Block | Gas used | L1 fee (HSK) | Total cost (HSK) |
|----------|---------|-----------|-------|----------|--------------|------------------|
| SignalRegistry | `0x49C1205aEcDe88d2Cd0122e67C7681711776BC6b` | `0x02efebeb6f933fb853b9081d17eee2f2e7fd6d4eb9019c38d93f71517e4e1bfa` | 30,751,453 | 717,599 | 0.0001174 | 0.3589169 |
| GuardedVault | `0xA82A47aa05a4990755E971C810Ecbe18EDc95B66` | `0x0714cb9707deb12bab737dcb848dd6bbb99f2be16b4f3dbf472f503443be1275` | 30,751,453 | 1,170,724 | 0.0001752 | 0.5855372 |

**Explorer:**
- SignalRegistry: https://hsk.blockscout.com/address/0x49C1205aEcDe88d2Cd0122e67C7681711776BC6b
- GuardedVault: https://hsk.blockscout.com/address/0xA82A47aa05a4990755E971C810Ecbe18EDc95B66
- Tx 1: https://hsk.blockscout.com/tx/0x02efebeb6f933fb853b9081d17eee2f2e7fd6d4eb9019c38d93f71517e4e1bfa
- Tx 2: https://hsk.blockscout.com/tx/0x0714cb9707deb12bab737dcb848dd6bbb99f2be16b4f3dbf472f503443be1275

**Verification (live RPC, 28 Nov 14:15 WIB):**
- Both contracts return non-empty bytecode (`cast code`): SignalRegistry
  5,721 bytes, GuardedVault 8,837 bytes — `is_contract = true`.
- Both receipts status 1 (success), effective gas price 500,000,000,001 wei
  (~500 gwei, the fixed mainnet price).
- `owner()` on both contracts = task wallet
  `0x0f9C24dF885e525586dC3290255847F16a467adA`.
- No live-swap function exists in v1 — paper-trading ledger only, same
  bytecode as the testnet deploy (same deployer + same nonces 0/1, so the
  mainnet addresses are IDENTICAL to the testnet ones — expected, and the
  two chains are independent).

## Cost reconciliation (exact, verified)

- Balance before: **6.396 HSK** (`cast balance`, chain 177).
- Balance after: **5.451545878443642165 HSK** (re-checked, stable).
- Total spent: **0.944454121556357835 HSK**, made of:
  - L2 execution gas: 1,888,323 gas × 500,000,000,001 wei =
    0.944161500001888323 HSK.
  - OP Stack L1 data fee (charged on top of L2 gas, from the receipts):
    0.000117387220246354 + 0.000175234334223158 =
    0.000292621554469512 HSK.
  - 0.944161500001888323 + 0.000292621554469512 =
    0.944454121556357835 HSK — **matches the balance drop exactly**.
- Remaining balance (5.4515 HSK) covers many future mainnet txs at the
  current burn (each loop cycle is a few small txs, ~0.001–0.01 HSK).

## Pre-deploy checks (all passed)

- `forge build`: clean (lint warnings only, no errors).
- `forge test`: **27/27 passed** (same contracts as testnet, no changes).
- Dry-run simulation on mainnet (`forge script ... --rpc-url hsk_mainnet`,
  no broadcast): success; predicted addresses matched the final ones;
  estimated total gas 2,454,819 (actual 1,888,323 — simulation over-estimates).
- Mainnet chain ID confirmed 177; gas price confirmed ~500 gwei.

## Safety

- Private key used only as a transient env var (`PRIVATE_KEY`), unset
  immediately after the broadcast; never printed, logged, or committed.
- Forge cache files holding signed-tx recovery data
  (`cache/Deploy.s.sol/177/run-latest.json*`) deleted after the deploy
  (DAY1 precedent). Broadcast record kept:
  `broadcast/Deploy.s.sol/177/run-latest.json` (public tx data only).
- Testnet contracts untouched:
  SignalRegistry `0x49C1205aEcDe88d2Cd0122e67C7681711776BC6b` and
  GuardedVault `0xA82A47aa05a4990755E971C810Ecbe18EDc95B66` on chain 133
  (same addresses as mainnet — different chains, independent state).
- Main wallet 0xDB80… never used (seed considered leaked).

## What is NOT done yet (separate steps)

- **Agent switch: DONE 28 Nov ~14:20 WIB (see DAY4-MAINNET.md).**
  `agent/loop.py` gained a `--network mainnet` flag (guard kept: it
  verifies the RPC chain is 177); first live mainnet cycle recorded
  3 signals on-chain (all REJECTED), cost 0.2940898 HSK. Testnet state
  untouched.
- Mainnet record so far: 3 signals, 0 positions (all 3 first-cycle
  signals REJECTED — gaps below the fire threshold). The testnet record
  (10 signals, 3 positions, 7 graded) stays on testnet and is NOT
  migrated.
- Grader + dashboard still point at testnet — they need the same
  --network treatment before mainnet signals can be graded/shown.
- Contract source verification on BlockScout (`forge verify-contract`)
  not attempted — record the addresses + tx hashes for the submission;
  verification is optional polish.

## Next

1. ~~Point the agent loop at mainnet~~ — DONE 28 Nov (DAY4-MAINNET.md).
   Next: run a few mainnet cycles/day; grade mainnet signals 0–2 when
   due (~29 Nov 14:20 WIB) — grader needs the --network treatment first.
2. Record the ±90s demo video against the mainnet deployment.
3. Submit by Thu 3 Dec 2026, 11:00 WIB (target 09:00).
