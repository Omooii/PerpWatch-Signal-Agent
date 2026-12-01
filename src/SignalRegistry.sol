// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title SignalRegistry — PerpWatch Signal Agent (HSK Chain Horizon, Track 1)
/// @notice On-chain log of every signal the agent sees and every decision it
///         makes. The agent is the only writer; anyone can read and grade it.
/// @dev Status 26 Nov 2026 (Day 1): COMPILED + 27/27 forge tests pass
///      (see test/). NOT yet deployed — testnet deploy is blocked on tHSK:
///      the task wallet holds 0 tHSK and both faucets need a browser step
///      (official faucet.hsk.xyz web form; thirdweb needs Turnstile + login).
///      Do NOT deploy this to mainnet until the testnet deployment has run
///      a full paper-trading loop.
///      Design follows the research in ../research.md §8 (Concept 1) and the
///      Avow precedent (§7): decisions are recorded with the evidence that
///      produced them, and outcomes are graded later (Brier score), so the
///      track record is auditable instead of a profit claim.
contract SignalRegistry {
    address public owner;
    address public agent;

    enum Decision { REJECTED, PAPER_FILL, LIVE_SWAP }

    struct Signal {
        uint64 timestamp;
        // Venue the signal came from: 0 = Hyperliquid, 1 = HSKSwap TWAP
        uint8 venue;
        address asset;          // WETH / WBTC / WHSK on HSK Chain
        bool isLong;            // true = buy signal, false = sell signal
        uint16 confidenceBps;   // 0..10000, agent's stated confidence
        uint256 twapPrice;      // HSKSwap 5-min TWAP price (USDT, 6 decimals)
        uint256 referencePrice; // off-chain reference (Chainlink, USDT, 6 dec)
        uint16 twapDeviationBps; // |twap - reference| / reference, in bps
        Decision decision;
        string reason;          // why rejected / why filled, e.g. "fee>edge"
    }

    struct Outcome {
        bool graded;
        bool won;               // did the signal direction pay off at horizon?
        uint256 horizonPrice;   // TWAP at the grading horizon
        uint256 brierScoreBps;  // (confidence - outcome)^2, 0..10000
    }

    Signal[] public signals;
    mapping(uint256 => Outcome) public outcomes;

    event SignalRecorded(
        uint256 indexed id,
        uint8 venue,
        address indexed asset,
        bool isLong,
        uint16 confidenceBps,
        Decision decision
    );
    event SignalGraded(uint256 indexed id, bool won, uint256 brierScoreBps);

    modifier onlyOwner() {
        require(msg.sender == owner, "not owner");
        _;
    }

    modifier onlyAgent() {
        require(msg.sender == agent, "not agent");
        _;
    }

    constructor(address _agent) {
        owner = msg.sender;
        agent = _agent;
    }

    function setAgent(address _agent) external onlyOwner {
        agent = _agent;
    }

    /// @notice Record one signal + the decision taken on it.
    /// @dev The agent MUST call this for every signal it evaluates, including
    ///      rejections — a log that only shows winners is worthless.
    function recordSignal(
        uint8 venue,
        address asset,
        bool isLong,
        uint16 confidenceBps,
        uint256 twapPrice,
        uint256 referencePrice,
        uint16 twapDeviationBps,
        Decision decision,
        string calldata reason
    ) external onlyAgent returns (uint256 id) {
        require(confidenceBps <= 10000, "confidence > 100%");
        require(twapDeviationBps <= 10000, "deviation > 100%");
        id = signals.length;
        signals.push(
            Signal({
                timestamp: uint64(block.timestamp),
                venue: venue,
                asset: asset,
                isLong: isLong,
                confidenceBps: confidenceBps,
                twapPrice: twapPrice,
                referencePrice: referencePrice,
                twapDeviationBps: twapDeviationBps,
                decision: decision,
                reason: reason
            })
        );
        emit SignalRecorded(id, venue, asset, isLong, confidenceBps, decision);
    }

    /// @notice Grade a past signal once its horizon has passed.
    /// @dev Grading is done by the agent (off-chain price lookup) and is
    ///      itself auditable: horizonPrice is stored, so anyone can recompute
    ///      the Brier score from the recorded confidence.
    function gradeSignal(
        uint256 id,
        bool won,
        uint256 horizonPrice
    ) external onlyAgent {
        require(id < signals.length, "no such signal");
        require(!outcomes[id].graded, "already graded");
        uint256 p = signals[id].confidenceBps;
        // Brier score for a binary outcome, in bps: (p - outcome)^2 / 10000.
        // p is in bps (0..10000); outcome is 10000 if won, else 0.
        uint256 outcomeBps = won ? 10000 : 0;
        uint256 diff = p > outcomeBps ? p - outcomeBps : outcomeBps - p;
        uint256 brier = (diff * diff) / 10000;
        outcomes[id] = Outcome({
            graded: true,
            won: won,
            horizonPrice: horizonPrice,
            brierScoreBps: brier
        });
        emit SignalGraded(id, won, brier);
    }

    function signalCount() external view returns (uint256) {
        return signals.length;
    }
}
