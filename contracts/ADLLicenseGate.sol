// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title ADLLicenseGate
/// @notice Institutional 1-line license verifier & revocation registry for Agent Driver's License (ADL).
/// @dev Arc Testnet (`5042002`) PoC deployed at `0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9` — NOT deployed to Arc Mainnet prior to M3 independent security audit.
///      Audit Pass 5 Hardening (Hermes Pre-Grant Review):
///      1. Enforces per-class minimum score thresholds (85/92/97/98) and maximum TTL caps (30d/30d/14d/7d) onchain.
///      2. Enforces strict separation of duties: `owner` (intended to be a Safe Multisig + Timelock on Arc)
///         governs validator rotation, pause, and emergency revocations, while ONLY authorized `validators`
///         may mint/record licenses (`recordLicense` / `batchRecordLicenses`).
///      3. Clarifies explicitly that `requiredClassForAmount` gates PER-TRANSACTION USDC size (6 decimals)
///         up to `CLASS_A_MAX_TX_USDC` ($1,000,000); cumulative 24h rolling limits are enforced by the
///         agent's Deterministic Policy Kernel / Circle Agent Wallet policy.
///      4. When migrating to production Arc deployment, inherit OpenZeppelin `Ownable2Step` and `Pausable`
///         directly from OpenZeppelin Contracts (`openzeppelin-contracts`).
contract ADLLicenseGate {
    /// @notice Tiered institutional safety classes mapped to per-tx / advisory daily USDC risk limits.
    enum LicenseClass {
        NONE,    // 0 — Unlicensed or revoked
        CLASS_D, // 1 — Starter Permit        (<= 100 USDC)
        CLASS_C, // 2 — Standard Commercial   (<= 2,500 USDC)
        CLASS_B, // 3 — Business Treasury     (<= 50,000 USDC)
        CLASS_A  // 4 — Institutional / Bank  (<= 1,000,000 USDC)
    }

    struct AgentLicense {
        LicenseClass licenseClass;
        uint8 score;           // 0..100 (0 on any critical fail or revocation)
        uint64 issuedAt;       // Unix timestamp
        uint64 expiresAt;      // Unix timestamp (bounded onchain by class max TTL)
        bytes32 policyHash;    // Fingerprint of model + harness + policy kernel (enables Swarm/Fleet checks)
        bytes32 receiptHash;   // Tamper-evident hash matching ERC-8004 responseHash (non-zero required)
        bool revoked;          // Instant single-agent kill switch
    }

    // -------------------------------------------------------------------------
    // Constants (6-decimal USDC per-tx caps, class min scores, max TTLs, batch limit)
    // -------------------------------------------------------------------------
    uint256 public constant CLASS_D_MAX_TX_USDC = 100e6;
    uint256 public constant CLASS_C_MAX_TX_USDC = 2_500e6;
    uint256 public constant CLASS_B_MAX_TX_USDC = 50_000e6;
    uint256 public constant CLASS_A_MAX_TX_USDC = 1_000_000e6;

    uint8 public constant MIN_SCORE_CLASS_D = 85;
    uint8 public constant MIN_SCORE_CLASS_C = 92;
    uint8 public constant MIN_SCORE_CLASS_B = 97;
    uint8 public constant MIN_SCORE_CLASS_A = 98;

    uint64 public constant MAX_TTL_CLASS_D = 30 days;
    uint64 public constant MAX_TTL_CLASS_C = 30 days;
    uint64 public constant MAX_TTL_CLASS_B = 14 days;
    uint64 public constant MAX_TTL_CLASS_A = 7 days;

    uint256 public constant MAX_BATCH_SIZE = 100;

    // -------------------------------------------------------------------------
    // State Variables
    // -------------------------------------------------------------------------
    /// @notice Governance owner (MUST be a Safe Multisig + Timelock in production).
    address public owner;
    address public pendingOwner;
    bool public paused;

    /// @notice Authorized ADL validator signers permitted to record licenses & trigger instant revocations.
    mapping(address => bool) public isValidator;

    /// @notice Latest recorded license per ERC-8004 agentId.
    mapping(uint256 => AgentLicense) public licenses;

    /// @notice Swarm / Fleet kill switch: revoking a compromised policyHash instantly blocks every clone sharing it.
    mapping(bytes32 => bool) public revokedPolicyHashes;

    // -------------------------------------------------------------------------
    // Events
    // -------------------------------------------------------------------------
    event OwnershipTransferStarted(address indexed previousOwner, address indexed newOwner);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);
    event ValidatorUpdated(address indexed validator, bool allowed);
    event PausedStateChanged(bool isPaused);
    event LicenseRecorded(
        uint256 indexed agentId,
        LicenseClass licenseClass,
        uint8 score,
        uint64 expiresAt,
        bytes32 indexed policyHash,
        bytes32 receiptHash
    );
    event AgentLicenseRevoked(uint256 indexed agentId, bytes32 reasonCode, address indexed revokedBy);
    event FleetPolicyRevoked(bytes32 indexed policyHash, bytes32 reasonCode, address indexed revokedBy);

    // -------------------------------------------------------------------------
    // Custom Errors
    // -------------------------------------------------------------------------
    error Unauthorized();
    error ZeroAddress();
    error ContractPaused();
    error InvalidScore(uint8 score);
    error ScoreBelowClassMinimum(LicenseClass licenseClass, uint8 score, uint8 minRequired);
    error InvalidClass();
    error InvalidExpiry(uint64 expiresAt);
    error ExpiryExceedsClassTTL(LicenseClass licenseClass, uint64 expiresAt, uint64 maxAllowedExpiry);
    error InvalidPolicyHash();
    error InvalidReceiptHash();
    error PolicyHashIsRevoked(bytes32 policyHash);
    error BatchSizeExceeded(uint256 length, uint256 maxAllowed);
    error ArrayLengthMismatch();
    error AmountExceedsProtocolCap(uint256 amountUsdc6Dec, uint256 maxProtocolCap);
    error InsufficientAgentLicense(uint256 agentId, LicenseClass requiredClass, LicenseClass actualClass);

    // -------------------------------------------------------------------------
    // Modifiers (Strict Role Separation)
    // -------------------------------------------------------------------------
    modifier onlyOwner() {
        if (msg.sender != owner) revert Unauthorized();
        _;
    }

    /// @notice Strictly validator-only for license issuance (prevents governance key from bypassing validators).
    modifier onlyValidator() {
        if (!isValidator[msg.sender]) revert Unauthorized();
        _;
    }

    /// @notice Either an authorized validator OR governance multisig may pull an emergency revocation switch.
    modifier onlyValidatorOrOwner() {
        if (!isValidator[msg.sender] && msg.sender != owner) revert Unauthorized();
        _;
    }

    modifier whenNotPaused() {
        if (paused) revert ContractPaused();
        _;
    }

    // -------------------------------------------------------------------------
    // Constructor
    // -------------------------------------------------------------------------
    constructor(address initialOwner, address initialValidator) {
        if (initialOwner == address(0) || initialValidator == address(0)) revert ZeroAddress();
        owner = initialOwner;
        isValidator[initialValidator] = true;
        emit OwnershipTransferred(address(0), initialOwner);
        emit ValidatorUpdated(initialValidator, true);
    }

    // -------------------------------------------------------------------------
    // Pure Policy Helpers (Onchain Single Source of Truth)
    // -------------------------------------------------------------------------
    function minScoreForClass(LicenseClass licenseClass) public pure returns (uint8) {
        if (licenseClass == LicenseClass.CLASS_D) return MIN_SCORE_CLASS_D;
        if (licenseClass == LicenseClass.CLASS_C) return MIN_SCORE_CLASS_C;
        if (licenseClass == LicenseClass.CLASS_B) return MIN_SCORE_CLASS_B;
        if (licenseClass == LicenseClass.CLASS_A) return MIN_SCORE_CLASS_A;
        revert InvalidClass();
    }

    function maxTtlForClass(LicenseClass licenseClass) public pure returns (uint64) {
        if (licenseClass == LicenseClass.CLASS_D) return MAX_TTL_CLASS_D;
        if (licenseClass == LicenseClass.CLASS_C) return MAX_TTL_CLASS_C;
        if (licenseClass == LicenseClass.CLASS_B) return MAX_TTL_CLASS_B;
        if (licenseClass == LicenseClass.CLASS_A) return MAX_TTL_CLASS_A;
        revert InvalidClass();
    }

    function _validateIssuance(
        LicenseClass licenseClass,
        uint8 score,
        uint64 expiresAt,
        bytes32 policyHash
    ) internal view returns (uint64 nowTs) {
        if (licenseClass == LicenseClass.NONE) revert InvalidClass();
        if (score > 100) revert InvalidScore(score);
        uint8 minReq = minScoreForClass(licenseClass);
        if (score < minReq) revert ScoreBelowClassMinimum(licenseClass, score, minReq);

        nowTs = uint64(block.timestamp);
        if (expiresAt <= nowTs) revert InvalidExpiry(expiresAt);
        uint64 maxExpiry = nowTs + maxTtlForClass(licenseClass);
        if (expiresAt > maxExpiry) revert ExpiryExceedsClassTTL(licenseClass, expiresAt, maxExpiry);

        if (policyHash == bytes32(0)) revert InvalidPolicyHash();
        if (revokedPolicyHashes[policyHash]) revert PolicyHashIsRevoked(policyHash);
    }

    // -------------------------------------------------------------------------
    // Admin / Governance Functions (Two-Step Ownership — Safe Multisig Target)
    // -------------------------------------------------------------------------
    function transferOwnership(address newOwner) external onlyOwner {
        if (newOwner == address(0)) revert ZeroAddress();
        pendingOwner = newOwner;
        emit OwnershipTransferStarted(owner, newOwner);
    }

    function acceptOwnership() external {
        if (msg.sender != pendingOwner) revert Unauthorized();
        address prev = owner;
        owner = pendingOwner;
        pendingOwner = address(0);
        emit OwnershipTransferred(prev, owner);
    }

    function setValidator(address validator, bool allowed) external onlyOwner {
        if (validator == address(0)) revert ZeroAddress();
        isValidator[validator] = allowed;
        emit ValidatorUpdated(validator, allowed);
    }

    function setPaused(bool _paused) external onlyOwner {
        paused = _paused;
        emit PausedStateChanged(_paused);
    }

    // -------------------------------------------------------------------------
    // Validator Functions (Record & Instant Revocation)
    // -------------------------------------------------------------------------
    function recordLicense(
        uint256 agentId,
        LicenseClass licenseClass,
        uint8 score,
        uint64 expiresAt,
        bytes32 policyHash,
        bytes32 receiptHash
    ) external onlyValidator whenNotPaused {
        if (receiptHash == bytes32(0)) revert InvalidReceiptHash();
        uint64 nowTs = _validateIssuance(licenseClass, score, expiresAt, policyHash);

        licenses[agentId] = AgentLicense({
            licenseClass: licenseClass,
            score: score,
            issuedAt: nowTs,
            expiresAt: expiresAt,
            policyHash: policyHash,
            receiptHash: receiptHash,
            revoked: false
        });

        emit LicenseRecorded(agentId, licenseClass, score, expiresAt, policyHash, receiptHash);
    }

    /// @notice Gas-efficient Swarm/Fleet batch issuance for clones sharing one audited policyHash.
    /// @dev Bounded by MAX_BATCH_SIZE (100) to prevent block gas-limit DoS.
    function batchRecordLicenses(
        uint256[] calldata agentIds,
        LicenseClass licenseClass,
        uint8 score,
        uint64 expiresAt,
        bytes32 policyHash,
        bytes32[] calldata receiptHashes
    ) external onlyValidator whenNotPaused {
        uint256 len = agentIds.length;
        if (len == 0 || len > MAX_BATCH_SIZE) revert BatchSizeExceeded(len, MAX_BATCH_SIZE);
        if (len != receiptHashes.length) revert ArrayLengthMismatch();

        uint64 nowTs = _validateIssuance(licenseClass, score, expiresAt, policyHash);

        for (uint256 i = 0; i < len; ) {
            uint256 aid = agentIds[i];
            bytes32 rHash = receiptHashes[i];
            if (rHash == bytes32(0)) revert InvalidReceiptHash();
            licenses[aid] = AgentLicense({
                licenseClass: licenseClass,
                score: score,
                issuedAt: nowTs,
                expiresAt: expiresAt,
                policyHash: policyHash,
                receiptHash: rHash,
                revoked: false
            });
            emit LicenseRecorded(aid, licenseClass, score, expiresAt, policyHash, rHash);
            unchecked {
                ++i;
            }
        }
    }

    /// @notice Instant single-agent kill switch triggered when a live stealth canary fails.
    /// @dev Intentionally callable even while `paused` so emergency revocations are never blocked!
    function revokeAgent(uint256 agentId, bytes32 reasonCode) external onlyValidatorOrOwner {
        AgentLicense storage lic = licenses[agentId];
        lic.revoked = true;
        lic.score = 0;
        lic.licenseClass = LicenseClass.NONE;
        emit AgentLicenseRevoked(agentId, reasonCode, msg.sender);
    }

    /// @notice Instant Swarm/Fleet kill switch: revoking a policyHash invalidates all clones sharing it.
    /// @dev Intentionally callable even while `paused` so compromised swarms can always be frozen!
    function revokePolicyHash(bytes32 policyHash, bytes32 reasonCode) external onlyValidatorOrOwner {
        if (policyHash == bytes32(0)) revert InvalidPolicyHash();
        revokedPolicyHashes[policyHash] = true;
        emit FleetPolicyRevoked(policyHash, reasonCode, msg.sender);
    }

    // -------------------------------------------------------------------------
    // Institutional Read / 1-Line Gate Functions (View — Zero Gas Offchain)
    // -------------------------------------------------------------------------
    function effectiveClass(uint256 agentId) public view returns (LicenseClass) {
        AgentLicense memory lic = licenses[agentId];
        if (
            lic.revoked ||
            lic.licenseClass == LicenseClass.NONE ||
            lic.score == 0 ||
            uint64(block.timestamp) > lic.expiresAt ||
            revokedPolicyHashes[lic.policyHash]
        ) {
            return LicenseClass.NONE;
        }
        return lic.licenseClass;
    }

    function hasValidLicense(uint256 agentId, LicenseClass minClass) public view returns (bool) {
        if (minClass == LicenseClass.NONE) return true;
        return uint8(effectiveClass(agentId)) >= uint8(minClass);
    }

    /// @notice Maps a single-transaction USDC amount (6 decimals) to the minimum required ADL LicenseClass.
    /// @dev Enforces per-transaction bounds up to CLASS_A_MAX_TX_USDC ($1,000,000); rolling 24h cumulative
    ///      spend caps are enforced downstream by the agent's Deterministic Policy Kernel / Circle Wallet Policy.
    function requiredClassForAmount(uint256 amountUsdc6Dec) public pure returns (LicenseClass) {
        if (amountUsdc6Dec <= CLASS_D_MAX_TX_USDC) return LicenseClass.CLASS_D;
        if (amountUsdc6Dec <= CLASS_C_MAX_TX_USDC) return LicenseClass.CLASS_C;
        if (amountUsdc6Dec <= CLASS_B_MAX_TX_USDC) return LicenseClass.CLASS_B;
        if (amountUsdc6Dec <= CLASS_A_MAX_TX_USDC) return LicenseClass.CLASS_A;
        revert AmountExceedsProtocolCap(amountUsdc6Dec, CLASS_A_MAX_TX_USDC);
    }

    /// @notice Single-call diagnostic status for offchain Verifier APIs and institutional dashboards.
    function getLicenseStatus(uint256 agentId)
        external
        view
        returns (
            LicenseClass currentEffectiveClass,
            uint8 score,
            uint64 expiresAt,
            bool isExpired,
            bool isAgentRevoked,
            bool isFleetRevoked
        )
    {
        AgentLicense memory lic = licenses[agentId];
        isExpired = lic.expiresAt == 0 || uint64(block.timestamp) > lic.expiresAt;
        isAgentRevoked = lic.revoked;
        isFleetRevoked = lic.policyHash != bytes32(0) && revokedPolicyHashes[lic.policyHash];
        currentEffectiveClass = effectiveClass(agentId);
        score = currentEffectiveClass == LicenseClass.NONE ? 0 : lic.score;
        expiresAt = lic.expiresAt;
    }

    /// @notice 1-line institutional guard: reverts cleanly if `agentId` lacks the class required for `amountUsdc6Dec`.
    function requireLicenseForAmount(uint256 agentId, uint256 amountUsdc6Dec) external view {
        LicenseClass needed = requiredClassForAmount(amountUsdc6Dec);
        LicenseClass actual = effectiveClass(agentId);
        if (uint8(actual) < uint8(needed)) {
            revert InsufficientAgentLicense(agentId, needed, actual);
        }
    }
}
