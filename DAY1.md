# Day 1 — 26 Nov 2026 (HSK Chain Horizon, Track 1)

**Repo:** `~/workspace/hackathons/hsk/perpwatch-signal-agent/`
**Deadline submit:** Thu 3 Dec 2026, 11:00 WIB. **Status end of day 1:**
contracts compile, **27/27 forge tests pass**, deploy script validated by
dry-run simulation — but the **testnet deploy is BLOCKED on tHSK** (see below).
Nothing is deployed, nothing is paid, nothing is submitted. Mainnet (chain
177) was not touched at all.

## What was done

1. **Foundry project** — Foundry 1.9.0 was already installed at
   `~/.foundry/bin` (forge/cast/anvil/chisel/foundryup); it is NOT on the
   default PATH, so every command needs
   `export PATH="$HOME/.foundry/bin:$PATH"`. `forge init --no-git` in the
   repo folder (a preparation slice from ~15:55 WIB already existed here:
   `BUILD-PLAN.md`, `contracts/*.sol` drafts, `agent/config.json`).
2. **Contracts moved to `src/`** (from the preparation `contracts/` folder)
   and finished:
   - `src/SignalRegistry.sol` — signal/decision log + Brier grading
     (agent-only writer, anyone can read/grade).
   - `src/GuardedVault.sol` — mandate-enforced paper-trading ledger:
     allow-list WETH/WBTC/WHSK, notional cap, cooldown, daily-loss cap,
     3% TWAP-deviation guard, min 1.5x reward/risk, permissionless
     stop-loss close. **No live-swap function in v1 (paper only).**
   - New code for this hackathon (patterns from PerpWatch/Avow, not a
     copy of the PerpWatch codebase).
3. **Tests** — `test/SignalRegistry.t.sol` (9 tests) +
   `test/GuardedVault.t.sol` (18 tests): mandate rejections, fee deduction
   on open + close, permissionless stop-loss close by a stranger, Brier
   math (7000 conf, won → 900; lost → 4900), daily-loss cap + next-day
   reset, short-position P&L. **Result: 27 passed, 0 failed.**
4. **Two compile fixes** (both in `GuardedVault.openPaperFill`):
   - 10-field struct literal → field-by-field storage writes ("stack too deep").
   - Then `via_ir = true` in `foundry.toml` (8 params + locals still
     exceeded the 16-slot stack in legacy codegen). Gas is re-measured
     before the mainnet deploy (research §4).
5. **Deploy script** — `script/Deploy.s.sol`: deploys SignalRegistry then
   GuardedVault; deployer (task wallet) is owner + agent on day 1.
   Private key is read from `~/workspace/wallets/evm-task/keypair.json`
   (mode 600) via env var only, never printed, never committed. Note: the
   key file stores the key **without** the `0x` prefix — add it when
   exporting (`PRIVATE_KEY="0x$(...)"`). A `forge script` dry-run created
   `cache/` with a sender-key file; it was inspected (keys only, no values)
   and deleted. `.gitignore` covers `out/`, `broadcast/`, `cache/`,
   `.env*`, `lib/`.

## Testnet facts (verified live 26 Nov)

- RPC `https://testnet.hskchain.net`: chain ID `0x85` (133) ✓, block 36,254,013.
- Gas price testnet: **~1.001 gwei** (vs 500 gwei on mainnet).
- Task wallet `0x0f9C24dF885e525586dC3290255847F16a467adA` balance: **0 tHSK**.
  Main wallet 0xDB80… and wallet #2 0x4672… also 0 tHSK on testnet.

## Dry-run deploy (simulation, NOT broadcast)

`forge script script/Deploy.s.sol --rpc-url hsk_testnet` (no `--broadcast`):

- SignalRegistry (predicted): `0x49C1205aEcDe88d2Cd0122e67C7681711776BC6b`
- GuardedVault (predicted): `0xA82A47aa05a4990755E971C810Ecbe18EDc95B66`
- Estimated total gas: **2,454,819**; estimated cost **~0.0049 tHSK**
  (at ~2 gwei max fee). One 0.01 tHSK faucet claim covers the deploy
  with ~2x margin. Predicted addresses hold only if the deployer nonce
  is still 0 at broadcast time.

## ⛔ BLOCKER — no tHSK, both faucets need a browser step

1. **Official faucet (docs.hskchain.net → faucet.hsk.xyz):** web form —
   connect wallet + enter address + verification steps. A direct fetch of
   the page was refused by the runtime (not retried).
2. **thirdweb faucet** (https://thirdweb.com/hashkey-chain-testnet/faucet,
   0.01 tHSK/day): the claim button calls
   `POST /api/testnet-faucet/claim` with `{chainId, toAddress,
   turnstileToken}` — a **Cloudflare Turnstile captcha token is required**,
   plus a thirdweb login. Found by reading the page's JS chunks; no
   documented programmatic API exists.
3. No other wallet holds tHSK (main + wallet #2 checked, both 0).
   No bridge path either (needs Sepolia ETH, also a web flow).

**What unblocks it (for the parent agent to decide):** a live-browser task
to claim 0.01 tHSK to the task wallet address from faucet.hsk.xyz (or
thirdweb), OR Tatang claims it from his phone (paste the task-wallet
address into the faucet). Once the wallet holds ≥0.01 tHSK, the deploy is
one command:

```shell
export PATH="$HOME/.foundry/bin:$PATH"
export PRIVATE_KEY="<your deploy wallet private key, with 0x prefix>"
cd ~/workspace/hackathons/hsk/perpwatch-signal-agent
forge script script/Deploy.s.sol --rpc-url hsk_testnet --broadcast
```

Then verify on https://testnet-explorer.hskchain.net
(`forge verify-contract` if the explorer supports it, else record the
addresses + tx hashes).

## Money / safety

- Spent: **$0**. No mainnet tx, no real funds, no signatures requested
  from anyone. The task wallet key was used only transiently (env var) for
  the dry-run simulation and was unset immediately after.
- Main wallet 0xDB80… was never used (seed considered leaked).

## Next (day 2, 27 Nov)

1. Unblock the faucet → broadcast deploy → verify on the testnet explorer →
   one full paper-trading loop end to end.
2. Agent skeleton: Hyperliquid feed + TWAP reader + Chainlink seatbelt +
   deterministic guards, 30–60s loop, `recordSignal` for EVERY signal
   including rejections.

## Deploy testnet — LIVE 26 Nov 19:43 WIB
- Faucet: 0,1 tHSK diklaim via browser (faucet.hskchain.net, reCAPTCHA) ke wallet tugas; tx faucet 0x99c2b18838b0f8519a7ffc025dc140d825fbfa4ac70dd6ba9a1f50d3cfda6568, blok 36255161. Saldo 0,1 tHSK (bukan 0,01 seperti panduan).
- Deploy `forge script script/Deploy.s.sol --rpc-url hsk_testnet --broadcast`, chain 133, gas 2.454.819 (~0,0049 tHSK), sukses on-chain:
  - SignalRegistry: 0x49C1205aEcDe88d2Cd0122e67C7681711776BC6b — tx 0x716aaa4886b330da0dbf32b139011495e70c9cf8ec80561ed1438b934206fa50
  - GuardedVault: 0xA82A47aa05a4990755E971C810Ecbe18EDc95B66 — tx 0xf05fbc5ddac1c2fb808860ba4465cc8f733729da2cb34eb014e2526fbecd29a4
  - Deployer: wallet tugas 0x0f9C24dF885e525586dC3290255847F16a467adA (owner + agent). Keduanya terverifikasi is_contract=true di testnet explorer.
- Mainnet (chain 177) TIDAK disentuh. Berikutnya (27 Nov): agen inti — feed Hyperliquid + TWAP + Chainlink seatbelt + guard, loop paper-trading di testnet.
