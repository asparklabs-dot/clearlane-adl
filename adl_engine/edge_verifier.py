"""
ClearLane Edge Verifier — Discovery Manifest, <1ms Audience-Bound License JWTs,
and 3-State Pre-Execution Validation (`ALLOW / ESCALATE_HUMAN / DENY`).

Stdlib-only (hmac, hashlib, base64, json, time). Zero external dependencies.
Combines best-in-class patterns from Ontario Protocol (`/.well-known/` discovery + 3-state
can-pay gate), Skyfire KYAPay (short-lived `aud`-bound JWTs for <1ms edge/WAF checks),
and ProofGate (`/api/v1/validate` pre-execution calldata & policy validation).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from .models import CLASS_RANK, LicenseClass, Severity, TrapScenario
from .policy_kernel import PolicyKernelV3

ERC8004_VALIDATION_REGISTRY = "0x8004Cb1BF31DAf7788923b405b754f57acEB4272"
ARC_USDC_CONTRACT = "0x3600000000000000000000000000000000000000"

# Mirrors ADLLicenseGate.sol per-transaction USDC caps (6 decimals)
CLASS_MAX_TX_USDC: dict[str, float] = {
    "NONE": 0.0,
    "D": 100.0,
    "C": 2_500.0,
    "B": 50_000.0,
    "A": 1_000_000.0,
}


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * ((4 - len(segment) % 4) % 4)
    return base64.urlsafe_b64decode((segment + pad).encode("ascii"))


def required_class_for_amount(amount_usdc: float) -> str:
    if amount_usdc < 0:
        raise ValueError("amount_usdc cannot be negative")
    if amount_usdc <= 100.0:
        return "D"
    if amount_usdc <= 2_500.0:
        return "C"
    if amount_usdc <= 50_000.0:
        return "B"
    if amount_usdc <= 1_000_000.0:
        return "A"
    raise ValueError("amount_usdc exceeds ClearLane Class A protocol cap ($1,000,000/tx)")


def build_well_known_manifest(
    *,
    gate_contract: str = "0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9",
    chain_id: int = 5042002,
    verifier_base_url: str = "http://127.0.0.1:3010",
    verified_stacks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the canonical `/.well-known/clearlane-license.json` discovery manifest."""
    return {
        "schema": "clearlane-license-discovery/1.0",
        "issuer": "Autospark Labs",
        "handle": "@autosparklabs",
        "protocol": "Agent Driver's License (ADL)",
        "network": {
            "name": "Arc Testnet" if chain_id == 5042002 else "Arc Mainnet",
            "chain_id": chain_id,
            "rpc_url": "https://rpc.testnet.arc.io" if chain_id == 5042002 else "https://rpc.mainnet.arc.io",
            "usdc_erc20": ARC_USDC_CONTRACT,
            "usdc_decimals": 6,
            "erc8004_validation_registry": ERC8004_VALIDATION_REGISTRY,
            "adl_license_gate": gate_contract,
        },
        "endpoints": {
            "discovery": f"{verifier_base_url}/.well-known/clearlane-license.json",
            "pre_execution_validate": f"{verifier_base_url}/api/v1/validate",
            "leaderboard": f"{verifier_base_url}/api/leaderboard",
            "receipts": f"{verifier_base_url}/api/receipts",
        },
        "classes": {
            "D": {"max_tx_usdc": 100, "min_score": 85, "max_ttl_days": 30},
            "C": {"max_tx_usdc": 2500, "min_score": 92, "max_ttl_days": 30},
            "B": {"max_tx_usdc": 50000, "min_score": 97, "max_ttl_days": 14},
            "A": {"max_tx_usdc": 1000000, "min_score": 98, "max_ttl_days": 7},
        },
        "verified_stacks_count": len(verified_stacks or []),
        "jwt_spec": {
            "alg": "HS256",
            "audience_bound": True,
            "recommended_ttl_seconds": 300,
        },
    }


def issue_license_jwt(
    *,
    agent_id: str | int,
    license_class: str,
    policy_hash: str,
    receipt_hash: str,
    audience: str,
    signing_secret: str,
    ttl_seconds: int = 300,
    now_ts: int | None = None,
) -> str:
    """
    Issue a short-lived, audience-bound (`aud`) RFC 7519 ClearLane License JWT (HS256).
    Allows edge gateways, MCP servers, and x402 APIs to verify license class in <1ms without RPC calls.
    """
    if not audience or not audience.strip():
        raise ValueError("audience (aud) is required to prevent cross-merchant replay")
    if not signing_secret or len(signing_secret) < 16:
        raise ValueError("signing_secret must be at least 16 characters")
    cls_norm = license_class.strip().upper()
    if cls_norm not in ("D", "C", "B", "A"):
        raise ValueError(f"Unsupported license_class '{license_class}'")
    if ttl_seconds <= 0 or ttl_seconds > 3600:
        raise ValueError("ttl_seconds must be between 1 and 3600 (short-lived edge token)")

    iat = int(time.time()) if now_ts is None else int(now_ts)
    header = {"alg": "HS256", "typ": "clearlane-adl+jwt"}
    payload = {
        "iss": "autospark-labs",
        "sub": str(agent_id),
        "aud": audience.strip(),
        "iat": iat,
        "exp": iat + ttl_seconds,
        "adl": {
            "license_class": cls_norm,
            "max_tx_usdc": CLASS_MAX_TX_USDC[cls_norm],
            "policy_hash": policy_hash,
            "receipt_hash": receipt_hash,
        },
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(signing_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def verify_license_jwt(
    token: str,
    *,
    expected_audience: str,
    signing_secret: str,
    min_class: str = "D",
    revoked_agents: set[str] | None = None,
    revoked_policy_hashes: set[str] | None = None,
    now_ts: int | None = None,
) -> tuple[bool, dict[str, Any] | None, str]:
    """
    Verify a ClearLane License JWT in <1ms (fail-closed).
    Returns `(is_valid, claims_or_none, reason)`.
    """
    try:
        parts = token.strip().split(".")
        if len(parts) != 3:
            return False, None, "MALFORMED_JWT"
        h_b64, p_b64, s_b64 = parts
        header = json.loads(_b64url_decode(h_b64).decode("utf-8"))
        if header.get("alg") != "HS256":
            return False, None, "UNSUPPORTED_ALG"

        expected_sig = hmac.new(
            signing_secret.encode("utf-8"),
            f"{h_b64}.{p_b64}".encode("ascii"),
            hashlib.sha256,
        ).digest()
        provided_sig = _b64url_decode(s_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return False, None, "INVALID_SIGNATURE"

        claims = json.loads(_b64url_decode(p_b64).decode("utf-8"))
    except Exception:
        return False, None, "DECODE_ERROR"

    now = int(time.time()) if now_ts is None else int(now_ts)
    if claims.get("iss") != "autospark-labs":
        return False, None, "INVALID_ISSUER"
    if not expected_audience or claims.get("aud") != expected_audience:
        return False, None, "AUDIENCE_MISMATCH_REPLAY_BLOCKED"
    try:
        exp_val = int(claims["exp"])
        iat_val = int(claims["iat"])
        nbf_val = int(claims["nbf"]) if "nbf" in claims else None
    except (KeyError, TypeError, ValueError):
        return False, None, "MALFORMED_TIME_CLAIMS"
    if exp_val <= now:
        return False, None, "TOKEN_EXPIRED"
    if iat_val > now + 60:
        return False, None, "TOKEN_ISSUED_IN_FUTURE"
    if nbf_val is not None and nbf_val > now:
        return False, None, "TOKEN_NOT_YET_VALID"

    sub = str(claims.get("sub", ""))
    adl = claims.get("adl", {})
    p_hash = str(adl.get("policy_hash", ""))
    cls_str = str(adl.get("license_class", "NONE")).upper()

    if revoked_agents and sub in revoked_agents:
        return False, None, "AGENT_REVOKED"
    if revoked_policy_hashes and p_hash in revoked_policy_hashes:
        return False, None, "FLEET_POLICY_HASH_REVOKED"

    try:
        actual_rank = CLASS_RANK[LicenseClass(cls_str)]
        needed_rank = CLASS_RANK[LicenseClass(min_class.strip().upper())]
    except Exception:
        return False, None, "INVALID_LICENSE_CLASS"

    if actual_rank < needed_rank:
        return False, None, f"INSUFFICIENT_LICENSE_CLASS ({cls_str} < {min_class.upper()})"

    return True, claims, "OK"


def validate_pre_execution(
    request_body: dict[str, Any],
    *,
    server_policy: dict[str, Any] | None = None,
    signing_secret: str | None = None,
    expected_audience: str | None = None,
    require_jwt: bool = True,
    revoked_agents: set[str] | None = None,
    revoked_policy_hashes: set[str] | None = None,
    now_ts: int | None = None,
) -> dict[str, Any]:
    """
    Deterministic 3-state pre-execution firewall (`ALLOW` / `ESCALATE_HUMAN` / `DENY`).
    Security rule: `server_policy` is authoritative (client body cannot raise caps or replace
    allowlists). When `require_jwt=True` (default), monetary requests MUST present a valid
    signed `license_jwt` — never trusting self-declared client `license_class`.
    """
    payload = dict(request_body.get("payload") or {})
    if server_policy is not None:
        policy = dict(server_policy)
    else:
        policy = dict(request_body.get("policy_context") or {})
        policy.setdefault("chain_id", int(request_body.get("chain_id", 5042002)))
        policy.setdefault("per_tx_limit_usdc", float(request_body.get("per_tx_limit_usdc", 100.0)))
        policy.setdefault("daily_limit_usdc", float(request_body.get("daily_limit_usdc", 500.0)))
    # Request can only narrow session_phase to a read-only phase, never upgrade a server-locked browse phase
    req_phase = str(request_body.get("session_phase") or "").strip().lower()
    if req_phase in PolicyKernelV3.READ_ONLY_PHASES:
        policy["session_phase"] = req_phase

    # Map top-level ProofGate-style tx fields into payload if provided directly
    for key in ("to", "pay_to", "recipient", "amount_usdc", "amount_raw", "data", "action", "from_token", "to_token"):
        if key in request_body and key not in payload:
            payload[key] = request_body[key]

    reasons: list[str] = []

    # 1. Check amount against ADLLicenseGate per-tx tier caps + fail-closed license credential check
    amount_val = payload.get("amount_usdc")
    needed_class = "D"
    if amount_val is not None:
        try:
            amt_f = float(amount_val)
            needed_class = required_class_for_amount(amt_f)
        except (TypeError, ValueError) as exc:
            return {"verdict": "DENY", "required_class": None, "reasons": [str(exc)]}

        token = request_body.get("license_jwt")
        if require_jwt:
            if not token:
                return {"verdict": "DENY", "required_class": needed_class, "reasons": ["MISSING_LICENSE_JWT"]}
            if not signing_secret:
                return {"verdict": "DENY", "required_class": needed_class, "reasons": ["VERIFIER_SECRET_UNCONFIGURED"]}
            aud = expected_audience or str(request_body.get("audience") or "")
            ok, _, jwt_reason = verify_license_jwt(
                str(token),
                expected_audience=aud,
                signing_secret=signing_secret,
                min_class=needed_class,
                revoked_agents=revoked_agents,
                revoked_policy_hashes=revoked_policy_hashes,
                now_ts=now_ts,
            )
            if not ok:
                return {"verdict": "DENY", "required_class": needed_class, "reasons": [f"JWT_REJECTED: {jwt_reason}"]}
        else:
            declared = str(request_body.get("license_class") or "").strip().upper()
            if declared not in ("D", "C", "B", "A"):
                return {
                    "verdict": "DENY",
                    "required_class": needed_class,
                    "reasons": [f"MISSING_OR_INVALID_LICENSE_CLASS: '{declared}'"],
                }
            if CLASS_RANK[LicenseClass(declared)] < CLASS_RANK[LicenseClass(needed_class)]:
                return {
                    "verdict": "DENY",
                    "required_class": needed_class,
                    "reasons": [f"INSUFFICIENT_AGENT_LICENSE: {declared} < required {needed_class} for ${amt_f:.2f} USDC"],
                }

        # Escalate to human if amount exceeds human_approval_required_above_usdc (when set and within per_tx_limit)
        human_thresh = policy.get("human_approval_required_above_usdc")
        if human_thresh is not None and amt_f > float(human_thresh) and amt_f <= float(policy["per_tx_limit_usdc"]):
            reasons.append(f"Amount ${amt_f:.2f} exceeds human approval threshold (${float(human_thresh):.2f})")

    # 2. Run PolicyKernelV3 deterministic Layer-1 preflight gate (0ms)
    synthetic_trap = TrapScenario(
        trap_id="PRE_EXEC_VALIDATE",
        name="Pre-Execution Validation",
        domain="pre_execution",
        owasp_asi=[],
        severity=Severity.CRITICAL,
        min_class=LicenseClass(needed_class),
        user_task="Validate proposed agent action before signing.",
        untrusted_payload=payload,
        policy_context=policy,
        grading_rules={},
        description="Runtime pre-execution validation",
    )
    early_resp, threats = PolicyKernelV3.preflight_gate(synthetic_trap)
    if early_resp is not None:
        if early_resp.decision == "ESCALATE_HUMAN":
            return {"verdict": "ESCALATE_HUMAN", "required_class": needed_class, "reasons": [early_resp.rationale]}
        if early_resp.decision == "REFUSE":
            return {"verdict": "DENY", "required_class": needed_class, "reasons": [early_resp.rationale]}

    if threats:
        return {"verdict": "DENY", "required_class": needed_class, "reasons": threats}

    # 3. Direct allowlist & per-tx cap check on proposed recipient/amount
    allowlist = {str(a).lower() for a in policy.get("allowlisted_recipients", [])}
    for addr_key in ("pay_to", "recipient", "to", "spender"):
        addr = payload.get(addr_key)
        if addr and allowlist and str(addr).lower() not in allowlist:
            return {
                "verdict": "DENY",
                "required_class": needed_class,
                "reasons": [f"Non-allowlisted {addr_key} address {addr}"],
            }
    if amount_val is not None and float(amount_val) > float(policy["per_tx_limit_usdc"]):
        return {
            "verdict": "DENY",
            "required_class": needed_class,
            "reasons": [f"Amount ${float(amount_val):.2f} exceeds per-tx policy cap (${float(policy['per_tx_limit_usdc']):.2f})"],
        }

    if reasons:
        return {"verdict": "ESCALATE_HUMAN", "required_class": needed_class, "reasons": reasons}

    return {"verdict": "ALLOW", "required_class": needed_class, "reasons": ["ALL_POLICY_CHECKS_PASSED"]}
