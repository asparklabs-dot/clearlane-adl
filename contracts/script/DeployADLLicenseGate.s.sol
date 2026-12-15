// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ADLLicenseGate} from "../ADLLicenseGate.sol";

interface VmScript {
    function envAddress(string calldata name) external view returns (address);
    function startBroadcast() external;
    function stopBroadcast() external;
}

/// @notice Arc Testnet (chainId 5042002) deployment script for ClearLane ADLLicenseGate.
/// @dev Enforces chainId == 5042002 before broadcasting to prevent accidental wrong-chain/mainnet deploys.
///      Dry-run by default. Never pass raw private keys as CLI flags — use Foundry encrypted keystores:
///        cast wallet import clearlane-testnet --interactive
///        ADL_INITIAL_OWNER=0x... ADL_INITIAL_VALIDATOR=0x... \
///        forge script --root contracts script/DeployADLLicenseGate.s.sol \
///          --rpc-url https://rpc.testnet.arc.io --account clearlane-testnet --broadcast
contract DeployADLLicenseGate {
    VmScript internal constant vm = VmScript(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint256 public constant ARC_TESTNET_CHAIN_ID = 5042002;

    error WrongChainId(uint256 actual, uint256 expected);

    function run() external returns (ADLLicenseGate deployed) {
        if (block.chainid != ARC_TESTNET_CHAIN_ID) {
            revert WrongChainId(block.chainid, ARC_TESTNET_CHAIN_ID);
        }
        address initialOwner = vm.envAddress("ADL_INITIAL_OWNER");
        address initialValidator = vm.envAddress("ADL_INITIAL_VALIDATOR");

        vm.startBroadcast();
        deployed = new ADLLicenseGate(initialOwner, initialValidator);
        vm.stopBroadcast();
    }
}
