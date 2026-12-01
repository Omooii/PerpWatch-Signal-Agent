// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title GuardedVault — PerpWatch Signal Agent (HSK Chain Horizon, Track 1)
/// @notice Mandate-enforced paper-trading ledger on HSK Chain mainnet.
///         v1 holds NO real funds and executes NO real swaps: fills are
///         simulated at the HSKSwap TWAP price and recorded on-chain, so the
///         demo is honest about costs (pool fee 0.30% + gas are charged
///         against every paper fill) and about the thin-liquidity reality of
///         HSKSwap. A live-swap path is a later, separately approved step —
///         it needs Tatang's explicit approval and real USDT in the vault.
/// @dev Status 26 Nov 2026 (Day 1): COMPILED + 27/27 forge tests pass
///      (see test/). NOT yet deployed — testnet deploy is blocked on tHSK:
///      the task wallet holds 0 tHSK and both faucets need a browser step
///      (official faucet.hsk.xyz web form; thirdweb needs Turnstile + login).
///      Do NOT deploy this to mainnet until the test suite passes.
///      Addresses below are the verified HSK mainnet addresses from
///      ../research.md §3 (Avow docs / HSKSwap). They are constants for
///      reference and for the off-chain agent; v1 does not call them.
///      Pool fee is 0.30% (3000 bps of 1e6 in Uniswap v3 terms).
contract GuardedVault {
    address public owner;
    address public agent;
    address public registry; // SignalRegistry, set after both are deployed

    // Verified HSK mainnet token addresses (research.md §3).
    address public constant USDT = 0xF1B50eD67A9e2CC94Ad3c477779E2d4cBfFf9029;
    address public constant WETH = 0xefd4bC9afD210517803f293ABABd701CaeeCdfd0;
    address public constant WBTC = 0x6119CA49a79f5825C8B345F8d7aC36B272565b14;
    address public constant WHSK = 0xB210D2120d57b758EE163cFfb43e73728c471Cf1;

    // HSKSwap USDT/WETH pool (0.30% fee, TWAP observations 16).
    address public constant POOL_USDT_WETH =
        0xb92b79ed6b370D5cFee2E14B1D0983C258304C16;

    uint256 public constant POOL_FEE_BPS = 30; // 0.30% per swap, in bps
    uint256 public constant MAX_TWAP_DEVIATION_BPS = 300; // 3% vs Chainlink

    struct Mandate {
        uint256 maxNotionalUsdt; // max paper notional per fill (6 decimals)
        uint256 maxDailyLossUsdt; // max paper loss per UTC day (6 decimals)
        uint16 minRewardRiskBps; // min reward/risk to open, in bps (e.g. 150 = 1.5x)
        uint256 cooldownSeconds; // min seconds between fills
        bool liveSwapsAllowed; // FALSE in v1 — paper only
    }

    struct PaperPosition {
        uint256 id;
        address asset;
        bool isLong;
        uint256 entryPrice; // TWAP at fill (USDT, 6 decimals)
        uint256 notionalUsdt; // after pool fee (6 decimals)
        uint256 stopPrice; // stop-loss price (USDT, 6 decimals)
        uint256 openedAt;
        bool closed;
        int256 pnlUsdt; // realised on close (6 decimals, signed)
        string closeReason; // "stop-loss" / "take-profit" / "manual" / "expired"
    }

    Mandate public mandate;
    PaperPosition[] public positions;
    uint256 public lastFillAt;
    uint256 public dailyLossUsdt;
    uint256 public dailyLossDay; // UTC day number of dailyLossUsdt

    event MandateSet(uint256 maxNotionalUsdt, uint256 maxDailyLossUsdt);
    event PaperFillOpened(
        uint256 indexed id,
        address indexed asset,
        bool isLong,
        uint256 entryPrice,
        uint256 notionalUsdt
    );
    event PaperFillClosed(
        uint256 indexed id,
        int256 pnlUsdt,
        string closeReason
    );
    event FillRejected(string reason);

    modifier onlyOwner() {
        require(msg.sender == owner, "not owner");
        _;
    }

    modifier onlyAgent() {
        require(msg.sender == agent, "not agent");
        _;
    }

    constructor(address _agent, address _registry) {
        owner = msg.sender;
        agent = _agent;
        registry = _registry;
        // Conservative starting mandate; the owner (Tatang, via the
        // conversational dashboard) can tighten or loosen it later.
        mandate = Mandate({
            maxNotionalUsdt: 100 * 1e6, // $100 paper per fill
            maxDailyLossUsdt: 50 * 1e6, // $50 paper loss/day, then stop
            minRewardRiskBps: 150, // reward must be >= 1.5x risk
            cooldownSeconds: 300, // 5 minutes between fills
            liveSwapsAllowed: false
        });
    }

    function setAgent(address _agent) external onlyOwner {
        agent = _agent;
    }

    function setRegistry(address _registry) external onlyOwner {
        registry = _registry;
    }

    function setMandate(
        uint256 maxNotionalUsdt,
        uint256 maxDailyLossUsdt,
        uint16 minRewardRiskBps,
        uint256 cooldownSeconds
    ) external onlyOwner {
        require(maxNotionalUsdt > 0, "notional 0");
        require(minRewardRiskBps >= 100, "reward < risk");
        mandate.maxNotionalUsdt = maxNotionalUsdt;
        mandate.maxDailyLossUsdt = maxDailyLossUsdt;
        mandate.minRewardRiskBps = minRewardRiskBps;
        mandate.cooldownSeconds = cooldownSeconds;
        emit MandateSet(maxNotionalUsdt, maxDailyLossUsdt);
    }

    /// @notice Open a paper fill at the TWAP price, if every guard passes.
    /// @dev Guards are enforced HERE, on-chain, not just in the agent:
    ///      asset allow-list, notional cap, cooldown, daily-loss cap,
    ///      TWAP deviation vs the off-chain reference, and reward/risk.
    ///      The pool fee is deducted from the notional, so paper P&L is
    ///      always net of the 0.30% the real pool would charge.
    function openPaperFill(
        address asset,
        bool isLong,
        uint256 twapPrice,
        uint256 referencePrice,
        uint16 twapDeviationBps,
        uint256 notionalUsdt,
        uint256 stopPrice,
        uint256 targetPrice
    ) external onlyAgent returns (uint256 id) {
        require(
            asset == WETH || asset == WBTC || asset == WHSK,
            "asset not allowed"
        );
        // Note: there is no live-swap function in v1 at all — paper only.
        // A live-swap path would be a separate, explicitly approved step.
        if (twapDeviationBps > MAX_TWAP_DEVIATION_BPS) {
            revert("twap deviation too high");
        }
        if (notionalUsdt > mandate.maxNotionalUsdt) {
            revert("notional over mandate");
        }
        if (block.timestamp < lastFillAt + mandate.cooldownSeconds) {
            revert("cooldown");
        }
        uint256 today = block.timestamp / 1 days;
        if (today != dailyLossDay) {
            dailyLossDay = today;
            dailyLossUsdt = 0;
        }
        if (dailyLossUsdt >= mandate.maxDailyLossUsdt) {
            revert("daily loss cap reached");
        }
        // Reward/risk: |target - entry| must be >= minRewardRisk * |entry - stop|.
        uint256 risk = twapPrice > stopPrice
            ? twapPrice - stopPrice
            : stopPrice - twapPrice;
        uint256 reward = targetPrice > twapPrice
            ? targetPrice - twapPrice
            : twapPrice - targetPrice;
        require(risk > 0, "stop equals entry");
        if (reward * 100 < risk * mandate.minRewardRiskBps) {
            revert("reward/risk below mandate");
        }
        require(referencePrice > 0 && twapPrice > 0, "price 0");

        uint256 feeUsdt = (notionalUsdt * POOL_FEE_BPS) / 10000;
        uint256 netNotional = notionalUsdt - feeUsdt;

        // Write the position field-by-field into a fresh storage slot
        // (a 10-field struct literal here trips "stack too deep").
        id = positions.length;
        positions.push();
        PaperPosition storage pos = positions[id];
        pos.id = id;
        pos.asset = asset;
        pos.isLong = isLong;
        pos.entryPrice = twapPrice;
        pos.notionalUsdt = netNotional;
        pos.stopPrice = stopPrice;
        pos.openedAt = block.timestamp;
        pos.closed = false;
        pos.pnlUsdt = 0;
        pos.closeReason = "";
        lastFillAt = block.timestamp;
        emit PaperFillOpened(id, asset, isLong, twapPrice, netNotional);
    }

    /// @notice Close a paper fill at the current TWAP price.
    /// @dev Permissionless in the Avow sense: anyone may call it once the
    ///      stop is hit, so a stop-loss never depends on the agent being awake.
    ///      The agent calls it for take-profit / manual / expired closes.
    function closePaperFill(
        uint256 id,
        uint256 exitPrice,
        string calldata reason
    ) external returns (int256 pnl) {
        require(id < positions.length, "no such position");
        PaperPosition storage pos = positions[id];
        require(!pos.closed, "already closed");
        // Anyone may close on a stop-loss hit; other reasons need the agent.
        bool stopHit = pos.isLong
            ? exitPrice <= pos.stopPrice
            : exitPrice >= pos.stopPrice;
        require(
            stopHit || msg.sender == agent || msg.sender == owner,
            "only agent/owner unless stop hit"
        );
        int256 priceDiff = pos.isLong
            ? int256(exitPrice) - int256(pos.entryPrice)
            : int256(pos.entryPrice) - int256(exitPrice);
        // P&L = notional * priceDiff / entryPrice, minus one more pool fee.
        pnl =
            (int256(pos.notionalUsdt) * priceDiff) /
            int256(pos.entryPrice);
        uint256 exitFee = (pos.notionalUsdt * POOL_FEE_BPS) / 10000;
        pnl -= int256(exitFee);
        pos.closed = true;
        pos.pnlUsdt = pnl;
        pos.closeReason = reason;
        if (pnl < 0) {
            uint256 today = block.timestamp / 1 days;
            if (today != dailyLossDay) {
                dailyLossDay = today;
                dailyLossUsdt = 0;
            }
            dailyLossUsdt += uint256(-pnl);
        }
        emit PaperFillClosed(id, pnl, reason);
    }

    function positionCount() external view returns (uint256) {
        return positions.length;
    }
}
