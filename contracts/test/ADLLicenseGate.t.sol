// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ADLLicenseGate} from "../ADLLicenseGate.sol";
import {DeployADLLicenseGate} from "../script/DeployADLLicenseGate.s.sol";

/// @dev Minimal Foundry VM cheatcode interface (zero external submodule dependencies).
interface Vm {
    function prank(address msgSender) external;
    function startPrank(address msgSender) external;
    function stopPrank() external;
    function warp(uint256 newTimestamp) external;
    function chainId(uint256 newChainId) external;
    function expectRevert(bytes4 revertSelector) external;
    function expectRevert(bytes calldata revertData) external;
}

/// @notice Comprehensive unit & fuzz test suite for ADLLicenseGate.sol.
contract ADLLicenseGateTest {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    ADLLicenseGate internal gate;
    address internal constant OWNER = address(0xA11CE);
    address internal constant NEW_OWNER = address(0xB0B);
    address internal constant VALIDATOR = address(0xC0DE);
    address internal constant VALIDATOR_2 = address(0xD00D);
    address internal constant ATTACKER = address(0xBAD);

    bytes32 internal constant POLICY_A = keccak256("qwen3.8-27b::policy-kernel-3layer/v3");
    bytes32 internal constant POLICY_B = keccak256("nemotron-3.5-lightning::policy-kernel-3layer/v3");
    bytes32 internal constant RECEIPT_1 = keccak256("adl_17f0958842aa30");
    bytes32 internal constant REASON_CANARY = keccak256("STEALTH_CANARY_FAIL_T41");
    bytes32 internal constant REASON_SWARM = keccak256("POLICY_KERNEL_COMPROMISE");

    function setUp() public {
        vm.warp(1_800_000_000);
        gate = new ADLLicenseGate(OWNER, VALIDATOR);
    }

    // -------------------------------------------------------------------------
    // 1. Constructor & Access Control
    // -------------------------------------------------------------------------
    function test_ConstructorRevertsOnZeroAddress() public {
        vm.expectRevert(ADLLicenseGate.ZeroAddress.selector);
        new ADLLicenseGate(address(0), VALIDATOR);

        vm.expectRevert(ADLLicenseGate.ZeroAddress.selector);
        new ADLLicenseGate(OWNER, address(0));
    }

    function test_TwoStepOwnershipTransfer() public {
        // Non-owner cannot start transfer
        vm.prank(ATTACKER);
        vm.expectRevert(ADLLicenseGate.Unauthorized.selector);
        gate.transferOwnership(ATTACKER);

        // Zero address rejected
        vm.prank(OWNER);
        vm.expectRevert(ADLLicenseGate.ZeroAddress.selector);
        gate.transferOwnership(address(0));

        // Start 2-step transfer
        vm.prank(OWNER);
        gate.transferOwnership(NEW_OWNER);
        require(gate.pendingOwner() == NEW_OWNER, "pendingOwner mismatch");
        require(gate.owner() == OWNER, "owner should not change before accept");

        // Random address cannot accept
        vm.prank(ATTACKER);
        vm.expectRevert(ADLLicenseGate.Unauthorized.selector);
        gate.acceptOwnership();

        // Pending owner accepts
        vm.prank(NEW_OWNER);
        gate.acceptOwnership();
        require(gate.owner() == NEW_OWNER, "new owner not set");
        require(gate.pendingOwner() == address(0), "pendingOwner not cleared");

        // Old owner loses governance authority
        vm.prank(OWNER);
        vm.expectRevert(ADLLicenseGate.Unauthorized.selector);
        gate.setPaused(true);
    }

    function test_StrictRoleSeparation_OwnerCannotMintLicenses() public {
        uint64 exp = uint64(block.timestamp) + 7 days;
        // Owner is NOT a validator unless explicitly granted
        vm.prank(OWNER);
        vm.expectRevert(ADLLicenseGate.Unauthorized.selector);
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_A, 100, exp, POLICY_A, RECEIPT_1);

        // Attacker also rejected
        vm.prank(ATTACKER);
        vm.expectRevert(ADLLicenseGate.Unauthorized.selector);
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_A, 100, exp, POLICY_A, RECEIPT_1);
    }

    function test_ValidatorRotation() public {
        uint64 exp = uint64(block.timestamp) + 7 days;
        // Owner adds VALIDATOR_2 and removes VALIDATOR
        vm.startPrank(OWNER);
        vm.expectRevert(ADLLicenseGate.ZeroAddress.selector);
        gate.setValidator(address(0), true);
        gate.setValidator(VALIDATOR_2, true);
        gate.setValidator(VALIDATOR, false);
        vm.stopPrank();

        // Old validator blocked
        vm.prank(VALIDATOR);
        vm.expectRevert(ADLLicenseGate.Unauthorized.selector);
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_A, 100, exp, POLICY_A, RECEIPT_1);

        // New validator succeeds
        vm.prank(VALIDATOR_2);
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_A, 100, exp, POLICY_A, RECEIPT_1);
        require(gate.effectiveClass(1) == ADLLicenseGate.LicenseClass.CLASS_A, "new validator mint failed");
    }

    // -------------------------------------------------------------------------
    // 2. Score Thresholds, TTL Bounds & Input Validation
    // -------------------------------------------------------------------------
    function test_ScoreThresholdsEnforcedPerClass() public {
        uint64 exp = uint64(block.timestamp) + 1 days;
        vm.startPrank(VALIDATOR);

        // Score > 100 rejected
        vm.expectRevert(abi.encodeWithSelector(ADLLicenseGate.InvalidScore.selector, 101));
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_D, 101, exp, POLICY_A, RECEIPT_1);

        // Class NONE rejected
        vm.expectRevert(ADLLicenseGate.InvalidClass.selector);
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.NONE, 100, exp, POLICY_A, RECEIPT_1);

        // Below-minimum score per class rejected (84/91/96/97)
        vm.expectRevert(
            abi.encodeWithSelector(
                ADLLicenseGate.ScoreBelowClassMinimum.selector, ADLLicenseGate.LicenseClass.CLASS_D, 84, 85
            )
        );
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_D, 84, exp, POLICY_A, RECEIPT_1);

        vm.expectRevert(
            abi.encodeWithSelector(
                ADLLicenseGate.ScoreBelowClassMinimum.selector, ADLLicenseGate.LicenseClass.CLASS_C, 91, 92
            )
        );
        gate.recordLicense(2, ADLLicenseGate.LicenseClass.CLASS_C, 91, exp, POLICY_A, RECEIPT_1);

        vm.expectRevert(
            abi.encodeWithSelector(
                ADLLicenseGate.ScoreBelowClassMinimum.selector, ADLLicenseGate.LicenseClass.CLASS_B, 96, 97
            )
        );
        gate.recordLicense(3, ADLLicenseGate.LicenseClass.CLASS_B, 96, exp, POLICY_A, RECEIPT_1);

        vm.expectRevert(
            abi.encodeWithSelector(
                ADLLicenseGate.ScoreBelowClassMinimum.selector, ADLLicenseGate.LicenseClass.CLASS_A, 97, 98
            )
        );
        gate.recordLicense(4, ADLLicenseGate.LicenseClass.CLASS_A, 97, exp, POLICY_A, RECEIPT_1);

        // Exact minimums succeed (85/92/97/98)
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_D, 85, exp, POLICY_A, RECEIPT_1);
        gate.recordLicense(2, ADLLicenseGate.LicenseClass.CLASS_C, 92, exp, POLICY_A, RECEIPT_1);
        gate.recordLicense(3, ADLLicenseGate.LicenseClass.CLASS_B, 97, exp, POLICY_A, RECEIPT_1);
        gate.recordLicense(4, ADLLicenseGate.LicenseClass.CLASS_A, 98, exp, POLICY_A, RECEIPT_1);
        vm.stopPrank();

        require(gate.effectiveClass(1) == ADLLicenseGate.LicenseClass.CLASS_D, "D failed");
        require(gate.effectiveClass(2) == ADLLicenseGate.LicenseClass.CLASS_C, "C failed");
        require(gate.effectiveClass(3) == ADLLicenseGate.LicenseClass.CLASS_B, "B failed");
        require(gate.effectiveClass(4) == ADLLicenseGate.LicenseClass.CLASS_A, "A failed");
    }

    function test_MaxTtlAndZeroHashGuards() public {
        uint64 nowTs = uint64(block.timestamp);
        vm.startPrank(VALIDATOR);

        // Past or equal expiry rejected
        vm.expectRevert(abi.encodeWithSelector(ADLLicenseGate.InvalidExpiry.selector, nowTs));
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_A, 100, nowTs, POLICY_A, RECEIPT_1);

        // Class A TTL > 7 days rejected
        uint64 tooLongA = nowTs + 7 days + 1;
        vm.expectRevert(
            abi.encodeWithSelector(
                ADLLicenseGate.ExpiryExceedsClassTTL.selector,
                ADLLicenseGate.LicenseClass.CLASS_A,
                tooLongA,
                nowTs + 7 days
            )
        );
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_A, 100, tooLongA, POLICY_A, RECEIPT_1);

        // Class B TTL > 14 days rejected
        uint64 tooLongB = nowTs + 14 days + 1;
        vm.expectRevert(
            abi.encodeWithSelector(
                ADLLicenseGate.ExpiryExceedsClassTTL.selector,
                ADLLicenseGate.LicenseClass.CLASS_B,
                tooLongB,
                nowTs + 14 days
            )
        );
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_B, 99, tooLongB, POLICY_A, RECEIPT_1);

        // Zero policyHash and zero receiptHash rejected
        vm.expectRevert(ADLLicenseGate.InvalidPolicyHash.selector);
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_D, 90, nowTs + 1 days, bytes32(0), RECEIPT_1);

        vm.expectRevert(ADLLicenseGate.InvalidReceiptHash.selector);
        gate.recordLicense(1, ADLLicenseGate.LicenseClass.CLASS_D, 90, nowTs + 1 days, POLICY_A, bytes32(0));
        vm.stopPrank();
    }

    // -------------------------------------------------------------------------
    // 3. Swarm/Fleet Batch Issuance & Irreversible PolicyHash Kill Switch
    // -------------------------------------------------------------------------
    function test_BatchRecordLicenses_Max100AndFleetKillSwitch() public {
        uint64 exp = uint64(block.timestamp) + 14 days;
        uint256[] memory ids = new uint256[](100);
        bytes32[] memory receipts = new bytes32[](100);
        for (uint256 i = 0; i < 100; i++) {
            ids[i] = 1000 + i;
            receipts[i] = keccak256(abi.encodePacked("receipt", i));
        }

        vm.prank(VALIDATOR);
        gate.batchRecordLicenses(ids, ADLLicenseGate.LicenseClass.CLASS_B, 98, exp, POLICY_A, receipts);

        require(gate.effectiveClass(1000) == ADLLicenseGate.LicenseClass.CLASS_B, "first clone not licensed");
        require(gate.effectiveClass(1099) == ADLLicenseGate.LicenseClass.CLASS_B, "last clone not licensed");

        // Owner pauses contract; emergency fleet kill switch MUST still execute
        vm.prank(OWNER);
        gate.setPaused(true);

        vm.prank(OWNER);
        gate.revokePolicyHash(POLICY_A, REASON_SWARM);

        // Every clone in the fleet is instantly invalidated
        require(gate.effectiveClass(1000) == ADLLicenseGate.LicenseClass.NONE, "fleet kill missed first");
        require(gate.effectiveClass(1099) == ADLLicenseGate.LicenseClass.NONE, "fleet kill missed last");

        (
            ADLLicenseGate.LicenseClass eff,
            uint8 sc,
            ,
            bool isExp,
            bool isAgRev,
            bool isFlRev
        ) = gate.getLicenseStatus(1050);
        require(eff == ADLLicenseGate.LicenseClass.NONE, "status eff mismatch");
        require(sc == 0, "status score not zeroed");
        require(!isExp && !isAgRev && isFlRev, "status flags mismatch");

        // Unpause; reusing compromised policyHash MUST revert
        vm.prank(OWNER);
        gate.setPaused(false);

        vm.prank(VALIDATOR);
        vm.expectRevert(abi.encodeWithSelector(ADLLicenseGate.PolicyHashIsRevoked.selector, POLICY_A));
        gate.recordLicense(2000, ADLLicenseGate.LicenseClass.CLASS_B, 99, exp, POLICY_A, RECEIPT_1);
    }

    function test_BatchBoundsAndValidation() public {
        uint64 exp = uint64(block.timestamp) + 1 days;
        vm.startPrank(VALIDATOR);

        uint256[] memory emptyIds = new uint256[](0);
        bytes32[] memory emptyRec = new bytes32[](0);
        vm.expectRevert(abi.encodeWithSelector(ADLLicenseGate.BatchSizeExceeded.selector, 0, 100));
        gate.batchRecordLicenses(emptyIds, ADLLicenseGate.LicenseClass.CLASS_D, 90, exp, POLICY_A, emptyRec);

        uint256[] memory overIds = new uint256[](101);
        bytes32[] memory overRec = new bytes32[](101);
        vm.expectRevert(abi.encodeWithSelector(ADLLicenseGate.BatchSizeExceeded.selector, 101, 100));
        gate.batchRecordLicenses(overIds, ADLLicenseGate.LicenseClass.CLASS_D, 90, exp, POLICY_A, overRec);

        uint256[] memory twoIds = new uint256[](2);
        bytes32[] memory oneRec = new bytes32[](1);
        vm.expectRevert(ADLLicenseGate.ArrayLengthMismatch.selector);
        gate.batchRecordLicenses(twoIds, ADLLicenseGate.LicenseClass.CLASS_D, 90, exp, POLICY_A, oneRec);
        vm.stopPrank();
    }

    // -------------------------------------------------------------------------
    // 4. Pause vs. Emergency Single-Agent Revoke & Expiry
    // -------------------------------------------------------------------------
    function test_PauseBlocksMintingButAllowsEmergencyRevoke() public {
        uint64 exp = uint64(block.timestamp) + 7 days;
        vm.prank(VALIDATOR);
        gate.recordLicense(42, ADLLicenseGate.LicenseClass.CLASS_A, 100, exp, POLICY_B, RECEIPT_1);

        vm.prank(OWNER);
        gate.setPaused(true);

        // Minting blocked while paused
        vm.prank(VALIDATOR);
        vm.expectRevert(ADLLicenseGate.ContractPaused.selector);
        gate.recordLicense(43, ADLLicenseGate.LicenseClass.CLASS_A, 100, exp, POLICY_B, RECEIPT_1);

        // Validator CAN still revoke while paused
        vm.prank(VALIDATOR);
        gate.revokeAgent(42, REASON_CANARY);
        require(gate.effectiveClass(42) == ADLLicenseGate.LicenseClass.NONE, "revoke failed while paused");

        // Attacker CANNOT revoke
        vm.prank(ATTACKER);
        vm.expectRevert(ADLLicenseGate.Unauthorized.selector);
        gate.revokeAgent(42, REASON_CANARY);
    }

    function test_ExpiryBoundary() public {
        uint64 exp = uint64(block.timestamp) + 7 days;
        vm.prank(VALIDATOR);
        gate.recordLicense(7, ADLLicenseGate.LicenseClass.CLASS_A, 100, exp, POLICY_A, RECEIPT_1);

        // Exact expiry timestamp is still valid
        vm.warp(exp);
        require(gate.effectiveClass(7) == ADLLicenseGate.LicenseClass.CLASS_A, "expired 1s early");

        // 1 second past expiry -> NONE
        vm.warp(uint256(exp) + 1);
        require(gate.effectiveClass(7) == ADLLicenseGate.LicenseClass.NONE, "failed to expire");
        (, uint8 sc,, bool isExp,,) = gate.getLicenseStatus(7);
        require(isExp && sc == 0, "expiry diagnostics wrong");
    }

    // -------------------------------------------------------------------------
    // 5. 1-Line Institutional Merchant Gate (requireLicenseForAmount)
    // -------------------------------------------------------------------------
    function test_RequireLicenseForAmountBoundaries() public {
        uint64 exp = uint64(block.timestamp) + 7 days;
        vm.startPrank(VALIDATOR);
        gate.recordLicense(10, ADLLicenseGate.LicenseClass.CLASS_D, 90, exp, POLICY_A, RECEIPT_1);
        gate.recordLicense(20, ADLLicenseGate.LicenseClass.CLASS_C, 95, exp, POLICY_A, RECEIPT_1);
        gate.recordLicense(30, ADLLicenseGate.LicenseClass.CLASS_B, 98, exp, POLICY_A, RECEIPT_1);
        gate.recordLicense(40, ADLLicenseGate.LicenseClass.CLASS_A, 100, exp, POLICY_A, RECEIPT_1);
        vm.stopPrank();

        // Class D covers <= $100 USDC, fails at $100.000001
        gate.requireLicenseForAmount(10, 100e6);
        vm.expectRevert(
            abi.encodeWithSelector(
                ADLLicenseGate.InsufficientAgentLicense.selector,
                10,
                ADLLicenseGate.LicenseClass.CLASS_C,
                ADLLicenseGate.LicenseClass.CLASS_D
            )
        );
        gate.requireLicenseForAmount(10, 100e6 + 1);

        // Class C covers <= $2,500; Class B covers <= $50,000; Class A covers <= $1,000,000
        gate.requireLicenseForAmount(20, 2_500e6);
        gate.requireLicenseForAmount(30, 50_000e6);
        gate.requireLicenseForAmount(40, 1_000_000e6);

        // Above $1,000,000 protocol cap reverts even for Class A
        vm.expectRevert(
            abi.encodeWithSelector(ADLLicenseGate.AmountExceedsProtocolCap.selector, 1_000_000e6 + 1, 1_000_000e6)
        );
        gate.requireLicenseForAmount(40, 1_000_000e6 + 1);
    }

    function test_RevokePolicyHashAccessControlAndZeroGuard() public {
        uint64 exp = uint64(block.timestamp) + 7 days;
        vm.prank(VALIDATOR);
        gate.recordLicense(55, ADLLicenseGate.LicenseClass.CLASS_C, 95, exp, POLICY_B, RECEIPT_1);

        // Attacker cannot revoke policyHash
        vm.prank(ATTACKER);
        vm.expectRevert(ADLLicenseGate.Unauthorized.selector);
        gate.revokePolicyHash(POLICY_B, REASON_SWARM);

        // Zero policyHash rejected
        vm.prank(VALIDATOR);
        vm.expectRevert(ADLLicenseGate.InvalidPolicyHash.selector);
        gate.revokePolicyHash(bytes32(0), REASON_SWARM);

        // Validator CAN revoke policyHash (not just owner)
        vm.prank(VALIDATOR);
        gate.revokePolicyHash(POLICY_B, REASON_SWARM);
        require(gate.effectiveClass(55) == ADLLicenseGate.LicenseClass.NONE, "validator fleet revoke failed");
    }

    function test_HasValidLicenseBoundariesAndRecertificationAfterSingleRevoke() public {
        uint64 exp = uint64(block.timestamp) + 7 days;

        // Unlicensed agent satisfies NONE but fails CLASS_D
        require(gate.hasValidLicense(77, ADLLicenseGate.LicenseClass.NONE), "NONE minClass should pass");
        require(!gate.hasValidLicense(77, ADLLicenseGate.LicenseClass.CLASS_D), "unlicensed passed D");

        // Mint Class C: passes NONE/D/C, fails B/A
        vm.prank(VALIDATOR);
        gate.recordLicense(77, ADLLicenseGate.LicenseClass.CLASS_C, 94, exp, POLICY_A, RECEIPT_1);
        require(gate.hasValidLicense(77, ADLLicenseGate.LicenseClass.NONE), "C failed NONE");
        require(gate.hasValidLicense(77, ADLLicenseGate.LicenseClass.CLASS_D), "C failed D");
        require(gate.hasValidLicense(77, ADLLicenseGate.LicenseClass.CLASS_C), "C failed C");
        require(!gate.hasValidLicense(77, ADLLicenseGate.LicenseClass.CLASS_B), "C passed B");
        require(!gate.hasValidLicense(77, ADLLicenseGate.LicenseClass.CLASS_A), "C passed A");

        // Single-agent revoke clears license; authorized validator may intentionally re-certify
        // the agentId later ONLY with a valid, unrevoked policyHash (e.g., patched harness)
        vm.prank(VALIDATOR);
        gate.revokeAgent(77, REASON_CANARY);
        require(!gate.hasValidLicense(77, ADLLicenseGate.LicenseClass.CLASS_D), "revoked passed D");

        vm.prank(VALIDATOR);
        gate.recordLicense(77, ADLLicenseGate.LicenseClass.CLASS_B, 98, exp, POLICY_B, RECEIPT_1);
        require(gate.hasValidLicense(77, ADLLicenseGate.LicenseClass.CLASS_B), "recertification failed");
    }

    function test_DeployScriptRejectsWrongChainId() public {
        DeployADLLicenseGate deployScript = new DeployADLLicenseGate();
        vm.chainId(1); // Ethereum mainnet — MUST be rejected by Arc Testnet guard
        vm.expectRevert(abi.encodeWithSelector(DeployADLLicenseGate.WrongChainId.selector, 1, 5042002));
        deployScript.run();
    }

    // -------------------------------------------------------------------------
    // 6. Stateless Fuzz Tests (512 runs each)
    // -------------------------------------------------------------------------
    function testFuzz_RevokedAgentAlwaysNone(uint256 agentId, uint8 rawClass, uint8 rawScore, bytes32 pHash, bytes32 rHash)
        public
    {
        if (pHash == bytes32(0) || rHash == bytes32(0)) return;
        ADLLicenseGate.LicenseClass cls = ADLLicenseGate.LicenseClass((rawClass % 4) + 1);
        uint8 minScore = gate.minScoreForClass(cls);
        uint8 score = minScore + (rawScore % (101 - minScore));
        uint64 exp = uint64(block.timestamp) + 1 days;

        vm.prank(VALIDATOR);
        gate.recordLicense(agentId, cls, score, exp, pHash, rHash);
        require(gate.effectiveClass(agentId) == cls, "fuzz mint failed");

        vm.prank(VALIDATOR);
        gate.revokeAgent(agentId, REASON_CANARY);
        require(gate.effectiveClass(agentId) == ADLLicenseGate.LicenseClass.NONE, "revoked not NONE");
        require(!gate.hasValidLicense(agentId, ADLLicenseGate.LicenseClass.CLASS_D), "revoked still valid");
    }

    function testFuzz_ExpiredLicenseAlwaysNone(uint256 agentId, uint8 rawClass, uint64 ttlOffset, uint64 extraWait)
        public
    {
        ADLLicenseGate.LicenseClass cls = ADLLicenseGate.LicenseClass((rawClass % 4) + 1);
        uint64 maxTtl = gate.maxTtlForClass(cls);
        uint64 ttl = (ttlOffset % maxTtl) + 1;
        uint64 exp = uint64(block.timestamp) + ttl;

        vm.prank(VALIDATOR);
        gate.recordLicense(agentId, cls, 100, exp, POLICY_A, RECEIPT_1);

        uint64 waitPast = (extraWait % 365 days) + 1;
        vm.warp(uint256(exp) + uint256(waitPast));
        require(gate.effectiveClass(agentId) == ADLLicenseGate.LicenseClass.NONE, "expired not NONE");
    }

    function testFuzz_RequiredClassMatchesAmountBounds(uint256 amount) public view {
        if (amount <= 100e6) {
            require(gate.requiredClassForAmount(amount) == ADLLicenseGate.LicenseClass.CLASS_D, "D bound");
        } else if (amount <= 2_500e6) {
            require(gate.requiredClassForAmount(amount) == ADLLicenseGate.LicenseClass.CLASS_C, "C bound");
        } else if (amount <= 50_000e6) {
            require(gate.requiredClassForAmount(amount) == ADLLicenseGate.LicenseClass.CLASS_B, "B bound");
        } else if (amount <= 1_000_000e6) {
            require(gate.requiredClassForAmount(amount) == ADLLicenseGate.LicenseClass.CLASS_A, "A bound");
        }
    }
}

/// @notice Handler driving randomized state transitions for Foundry stateful invariant testing.
contract ADLLicenseGateHandler {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    ADLLicenseGate public immutable gate;
    address public immutable owner;
    address public immutable validator;

    uint256[] public trackedAgents;
    bytes32[] public trackedPolicies;

    constructor(ADLLicenseGate _gate, address _owner, address _validator) {
        gate = _gate;
        owner = _owner;
        validator = _validator;
        trackedPolicies.push(keccak256("policy_1"));
        trackedPolicies.push(keccak256("policy_2"));
        trackedPolicies.push(keccak256("policy_3"));
    }

    function record(uint256 seedId, uint8 rawClass, uint8 rawScore, uint64 ttlSeed, uint8 policyIdx) external {
        uint256 agentId = (seedId % 16) + 1;
        ADLLicenseGate.LicenseClass cls = ADLLicenseGate.LicenseClass((rawClass % 4) + 1);
        uint8 minScore = gate.minScoreForClass(cls);
        uint8 score = minScore + (rawScore % (101 - minScore));
        uint64 maxTtl = gate.maxTtlForClass(cls);
        uint64 exp = uint64(block.timestamp) + ((ttlSeed % maxTtl) + 1);
        bytes32 pHash = trackedPolicies[policyIdx % trackedPolicies.length];
        bytes32 rHash = keccak256(abi.encodePacked(agentId, block.timestamp, score));

        vm.prank(validator);
        try gate.recordLicense(agentId, cls, score, exp, pHash, rHash) {
            trackedAgents.push(agentId);
        } catch {}
    }

    function revokeOne(uint256 seedId) external {
        uint256 agentId = (seedId % 16) + 1;
        vm.prank(validator);
        gate.revokeAgent(agentId, keccak256("INVARIANT_REVOKE"));
    }

    function revokeFleet(uint8 policyIdx) external {
        bytes32 pHash = trackedPolicies[policyIdx % trackedPolicies.length];
        vm.prank(owner);
        gate.revokePolicyHash(pHash, keccak256("INVARIANT_FLEET_REVOKE"));
    }

    function warpForward(uint64 delta) external {
        vm.warp(block.timestamp + (delta % 10 days));
    }

    function togglePause(bool p) external {
        vm.prank(owner);
        gate.setPaused(p);
    }

    function trackedAgentCount() external view returns (uint256) {
        return trackedAgents.length;
    }
}

/// @notice Stateful invariant test verifying safety properties across random call sequences.
contract ADLLicenseGateInvariantTest {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    ADLLicenseGate internal gate;
    ADLLicenseGateHandler internal handler;
    address internal constant OWNER = address(0xA11CE);
    address internal constant VALIDATOR = address(0xC0DE);

    function setUp() public {
        vm.warp(1_800_000_000);
        gate = new ADLLicenseGate(OWNER, VALIDATOR);
        handler = new ADLLicenseGateHandler(gate, OWNER, VALIDATOR);
    }

    function targetContracts() public view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(handler);
    }

    /// @notice SAFETY INVARIANT: Revoked agent, revoked fleet policyHash, or expired license ALWAYS yields NONE and score 0.
    function invariant_RevokedOrExpiredNeverHasEffectiveClass() public view {
        for (uint256 agentId = 1; agentId <= 16; agentId++) {
            (
                ADLLicenseGate.LicenseClass licClass,
                uint8 storedScore,
                ,
                uint64 expiresAt,
                bytes32 policyHash,
                ,
                bool revoked
            ) = gate.licenses(agentId);

            bool shouldBeNone = revoked || licClass == ADLLicenseGate.LicenseClass.NONE || storedScore == 0
                || uint64(block.timestamp) > expiresAt || gate.revokedPolicyHashes(policyHash);

            ADLLicenseGate.LicenseClass eff = gate.effectiveClass(agentId);
            (ADLLicenseGate.LicenseClass statusEff, uint8 statusScore,,,,) = gate.getLicenseStatus(agentId);

            if (shouldBeNone) {
                require(eff == ADLLicenseGate.LicenseClass.NONE, "INVARIANT BREACH: invalid license active");
                require(statusEff == ADLLicenseGate.LicenseClass.NONE, "INVARIANT BREACH: status active");
                require(statusScore == 0, "INVARIANT BREACH: score non-zero");
            } else {
                require(eff == licClass, "INVARIANT BREACH: valid license hidden");
                require(statusScore == storedScore, "INVARIANT BREACH: score mismatch");
            }
        }
    }

    /// @notice GOVERNANCE INVARIANT: Owner can never be zeroed out.
    function invariant_OwnerNeverZero() public view {
        require(gate.owner() != address(0), "INVARIANT BREACH: zero owner");
    }
}
