// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import "forge-std/Test.sol";
import "../src/SignalRegistry.sol";

contract SignalRegistryTest is Test {
    SignalRegistry public registry;
    address public agent = address(this);
    address public stranger = makeAddr("stranger");

    address public constant WETH = 0xefd4bC9afD210517803f293ABABd701CaeeCdfd0;

    function setUp() public {
        registry = new SignalRegistry(agent);
    }

    function testRecordSignal() public {
        uint256 id = registry.recordSignal(
            0, // Hyperliquid venue
            WETH,
            true, // long
            7000, // 70% confidence
            3000e6,
            2990e6,
            33, // 0.33% deviation
            SignalRegistry.Decision.PAPER_FILL,
            "fee ok, edge ok"
        );
        assertEq(id, 0);
        assertEq(registry.signalCount(), 1);

        (
            uint64 timestamp,
            uint8 venue,
            address asset,
            bool isLong,
            uint16 confidenceBps,
            uint256 twapPrice,
            uint256 referencePrice,
            uint16 twapDeviationBps,
            SignalRegistry.Decision decision,
            string memory reason
        ) = registry.signals(0);

        assertEq(timestamp, uint64(block.timestamp));
        assertEq(venue, 0);
        assertEq(asset, WETH);
        assertTrue(isLong);
        assertEq(confidenceBps, 7000);
        assertEq(twapPrice, 3000e6);
        assertEq(referencePrice, 2990e6);
        assertEq(twapDeviationBps, 33);
        assertEq(uint8(decision), uint8(SignalRegistry.Decision.PAPER_FILL));
        assertEq(reason, "fee ok, edge ok");
    }

    function testRecordSignalRevertsForNonAgent() public {
        vm.prank(stranger);
        vm.expectRevert("not agent");
        registry.recordSignal(
            0, WETH, true, 5000, 3000e6, 3000e6, 0,
            SignalRegistry.Decision.REJECTED, "not agent"
        );
    }

    function testRecordSignalRevertsOnConfidenceOver10000() public {
        vm.expectRevert("confidence > 100%");
        registry.recordSignal(
            0, WETH, true, 10001, 3000e6, 3000e6, 0,
            SignalRegistry.Decision.REJECTED, "bad confidence"
        );
    }

    function testRecordSignalRevertsOnDeviationOver10000() public {
        vm.expectRevert("deviation > 100%");
        registry.recordSignal(
            0, WETH, true, 5000, 3000e6, 3000e6, 10001,
            SignalRegistry.Decision.REJECTED, "bad deviation"
        );
    }

    function testGradeSignalBrierWon() public {
        registry.recordSignal(
            0, WETH, true, 7000, 3000e6, 3000e6, 0,
            SignalRegistry.Decision.PAPER_FILL, "fill"
        );
        registry.gradeSignal(0, true, 3200e6);
        (bool graded, bool won, uint256 horizonPrice, uint256 brier) =
            registry.outcomes(0);
        assertTrue(graded);
        assertTrue(won);
        assertEq(horizonPrice, 3200e6);
        // (7000 - 10000)^2 / 10000 = 900
        assertEq(brier, 900);
    }

    function testGradeSignalBrierLost() public {
        registry.recordSignal(
            0, WETH, true, 7000, 3000e6, 3000e6, 0,
            SignalRegistry.Decision.PAPER_FILL, "fill"
        );
        registry.gradeSignal(0, false, 2800e6);
        (bool graded, bool won, , uint256 brier) = registry.outcomes(0);
        assertTrue(graded);
        assertFalse(won);
        // (7000 - 0)^2 / 10000 = 4900
        assertEq(brier, 4900);
    }

    function testGradeSignalRevertsTwice() public {
        registry.recordSignal(
            0, WETH, true, 7000, 3000e6, 3000e6, 0,
            SignalRegistry.Decision.PAPER_FILL, "fill"
        );
        registry.gradeSignal(0, true, 3200e6);
        vm.expectRevert("already graded");
        registry.gradeSignal(0, true, 3200e6);
    }

    function testGradeSignalRevertsNonexistent() public {
        vm.expectRevert("no such signal");
        registry.gradeSignal(0, true, 3200e6);
    }

    function testSetAgentOnlyOwner() public {
        vm.prank(stranger);
        vm.expectRevert("not owner");
        registry.setAgent(stranger);
    }
}
