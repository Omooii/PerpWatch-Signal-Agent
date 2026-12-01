// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import "forge-std/Test.sol";
import "../src/GuardedVault.sol";
import "../src/SignalRegistry.sol";

contract GuardedVaultTest is Test {
    GuardedVault public vault;
    SignalRegistry public registry;
    address public agent = address(this);
    address public stranger = makeAddr("stranger");

    address public WETH;
    address public USDT;

    uint256 public constant TWAP = 3000e6; // $3,000, 6 decimals
    uint256 public constant REF = 3000e6;
    uint256 public constant NOTIONAL = 100e6; // $100 paper
    uint256 public constant STOP = 2900e6; // $100 risk
    uint256 public constant TARGET = 3200e6; // $200 reward = 2.0x risk

    function setUp() public {
        registry = new SignalRegistry(agent);
        vault = new GuardedVault(agent, address(registry));
        WETH = vault.WETH();
        USDT = vault.USDT();
        // First fill would hit the 300s cooldown if block.timestamp < 300
        // (forge starts at timestamp 1); warp past it. On a live chain the
        // timestamp is already far beyond it.
        vm.warp(1_000_000);
    }

    function openLong() internal returns (uint256 id) {
        id = vault.openPaperFill(
            WETH, true, TWAP, REF, 0, NOTIONAL, STOP, TARGET
        );
    }

    function testOpenPaperFillSuccessAndFee() public {
        uint256 id = openLong();
        assertEq(id, 0);
        assertEq(vault.positionCount(), 1);

        (
            ,
            ,
            ,
            uint256 entryPrice,
            uint256 notionalUsdt,
            uint256 stopPrice,
            ,
            bool closed,
            ,
            string memory closeReason0
        ) = vault.positions(0);

        assertEq(entryPrice, TWAP);
        // Pool fee 0.30% of $100 = $0.30 -> net notional $99.70
        assertEq(notionalUsdt, 99_700_000);
        assertEq(stopPrice, STOP);
        assertFalse(closed);
    }

    function testOpenRejectsDisallowedAsset() public {
        vm.expectRevert("asset not allowed");
        vault.openPaperFill(
            USDT, true, TWAP, REF, 0, NOTIONAL, STOP, TARGET
        );
    }

    function testOpenRejectsOverNotional() public {
        vm.expectRevert("notional over mandate");
        vault.openPaperFill(
            WETH, true, TWAP, REF, 0, 101e6, STOP, TARGET
        );
    }

    function testOpenRejectsHighDeviation() public {
        vm.expectRevert("twap deviation too high");
        vault.openPaperFill(
            WETH, true, TWAP, REF, 301, NOTIONAL, STOP, TARGET
        );
    }

    function testOpenRejectsLowRewardRisk() public {
        // Target $3,100: reward $100 vs risk $100 = 1.0x < 1.5x mandate
        vm.expectRevert("reward/risk below mandate");
        vault.openPaperFill(
            WETH, true, TWAP, REF, 0, NOTIONAL, STOP, 3100e6
        );
    }

    function testOpenRejectsStopEqualsEntry() public {
        vm.expectRevert("stop equals entry");
        vault.openPaperFill(
            WETH, true, TWAP, REF, 0, NOTIONAL, TWAP, TARGET
        );
    }

    function testOpenRejectsNonAgent() public {
        vm.prank(stranger);
        vm.expectRevert("not agent");
        vault.openPaperFill(
            WETH, true, TWAP, REF, 0, NOTIONAL, STOP, TARGET
        );
    }

    function testCooldownEnforced() public {
        openLong();
        uint256 t0 = block.timestamp;
        vm.warp(t0 + 100); // still inside 300s cooldown
        vm.expectRevert("cooldown");
        vault.openPaperFill(
            WETH, true, TWAP, REF, 0, NOTIONAL, STOP, TARGET
        );
        vm.warp(t0 + 300); // 300s total, cooldown over
        uint256 id = vault.openPaperFill(
            WETH, true, TWAP, REF, 0, NOTIONAL, STOP, TARGET
        );
        assertEq(id, 1);
    }

    function testCloseStopLossByStrangerPermissionless() public {
        openLong();
        // Anyone may close once the stop is hit — the agent need not be awake.
        vm.prank(stranger);
        int256 pnl = vault.closePaperFill(0, STOP, "stop-loss");
        // net 99,700,000 * (-100e6) / 3000e6 = -3,323,333; exit fee 299,100
        assertEq(pnl, -3_622_433);
        assertEq(vault.dailyLossUsdt(), 3_622_433);
        (,,,,,,, bool closed, int256 storedPnl, string memory reason) =
            vault.positions(0);
        assertTrue(closed);
        assertEq(storedPnl, -3_622_433);
        assertEq(reason, "stop-loss");
    }

    function testCloseTakeProfitByAgent() public {
        openLong();
        int256 pnl = vault.closePaperFill(0, TARGET, "take-profit");
        // net 99,700,000 * (200e6) / 3000e6 = 6,646,666; exit fee 299,100
        assertEq(pnl, 6_347_566);
        assertEq(vault.dailyLossUsdt(), 0); // wins do not count as loss
    }

    function testCloseNonStopByStrangerReverts() public {
        openLong();
        vm.prank(stranger);
        vm.expectRevert("only agent/owner unless stop hit");
        vault.closePaperFill(0, 3100e6, "manual");
    }

    function testCloseTwiceReverts() public {
        openLong();
        vault.closePaperFill(0, TARGET, "take-profit");
        vm.expectRevert("already closed");
        vault.closePaperFill(0, TARGET, "take-profit");
    }

    function testDailyLossCapBlocksNewFills() public {
        // Tighten the daily-loss cap to $1, then realise a bigger loss.
        vault.setMandate(100e6, 1e6, 150, 0);
        openLong();
        vault.closePaperFill(0, STOP, "stop-loss"); // loss 3,622,433
        assertEq(vault.dailyLossUsdt(), 3_622_433);
        vm.expectRevert("daily loss cap reached");
        vault.openPaperFill(
            WETH, true, TWAP, REF, 0, NOTIONAL, STOP, TARGET
        );
    }

    function testDailyLossResetsNextDay() public {
        vault.setMandate(100e6, 1e6, 150, 0);
        openLong();
        vault.closePaperFill(0, STOP, "stop-loss");
        uint256 t0 = block.timestamp;
        vm.warp(t0 + 1 days);
        uint256 id = vault.openPaperFill(
            WETH, true, TWAP, REF, 0, NOTIONAL, STOP, TARGET
        );
        assertEq(id, 1);
        assertEq(vault.dailyLossUsdt(), 0);
    }

    function testSetMandateOnlyOwner() public {
        vm.prank(stranger);
        vm.expectRevert("not owner");
        vault.setMandate(100e6, 50e6, 150, 300);
    }

    function testSetMandateRejectsRewardBelowRisk() public {
        vm.expectRevert("reward < risk");
        vault.setMandate(100e6, 50e6, 99, 300);
    }

    function testRegistryLink() public {
        assertEq(vault.registry(), address(registry));
    }

    function testShortPositionPnl() public {
        // Short WETH at $3,000, stop $3,100, target $2,800 (2.0x).
        uint256 id = vault.openPaperFill(
            WETH, false, TWAP, REF, 0, NOTIONAL, 3100e6, 2800e6
        );
        assertEq(id, 0);
        int256 pnl = vault.closePaperFill(0, 2800e6, "take-profit");
        // net 99,700,000 * (3000-2800)e6 / 3000e6 = 6,646,666; fee 299,100
        assertEq(pnl, 6_347_566);
    }
}
