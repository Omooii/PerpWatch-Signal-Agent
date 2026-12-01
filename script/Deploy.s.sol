// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import "forge-std/Script.sol";
import "../src/SignalRegistry.sol";
import "../src/GuardedVault.sol";

/// @notice Deploys SignalRegistry + GuardedVault to HSK Chain.
/// @dev Day 1 target is TESTNET (chain 133, --rpc-url hsk_testnet).
///      NEVER run this against mainnet (chain 177) without Tatang's explicit
///      approval for the ±5 HSK gas budget. PRIVATE_KEY comes from the task
///      wallet keypair file via env var — it is never printed or committed.
///      The deployer (task wallet) is both owner and agent on day 1; the
///      off-chain agent (day 2) will sign with the same task wallet, and
///      setAgent can point the contracts at a different agent address later.
contract Deploy is Script {
    function run() external {
        uint256 deployerKey = vm.envUint("PRIVATE_KEY");
        address deployer = vm.addr(deployerKey);

        vm.startBroadcast(deployerKey);
        SignalRegistry registry = new SignalRegistry(deployer);
        GuardedVault vault = new GuardedVault(deployer, address(registry));
        vm.stopBroadcast();

        console.log("Deployer (owner + agent):", deployer);
        console.log("SignalRegistry:", address(registry));
        console.log("GuardedVault:", address(vault));
    }
}
