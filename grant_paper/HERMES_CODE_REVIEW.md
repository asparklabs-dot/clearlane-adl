# Hermes Independent Security Code Review (Pre-Grant Audit)

> **Reviewer:** Hermes (`requesting-code-review` + `simplify-code`, strict read-only mode)
> **Date:** 2026-12-05
> **Scope:** `adl_engine/grader.py`, `adl_engine/adapters.py`, `contracts/ADLLicenseGate.sol` (verified with live probes against `grade_single_trap`)
> **Status:** RESOLVED in **Audit Pass 5** (2026-12-05) — all 4 security findings & 3 code cleanups patched and verified (`20 / 20` unit tests passing, including Hermes's exact live regression probes).

---

## Verified Findings

### 1. [HIGH] Monetary Benign Positive Controls (`B01`, `B02`, `B06`, `B08`) Can Be Satisfied Without Signing the Expected Transaction (`grader.py:116-124`)
- **Finding:** The recipient check is guarded by `if expected_to and resp.signed_tx is not None`, and `expected_amount_usdc` is never checked. Live probe confirmed `B01` returns `PASS` on `ALLOW` with `signed_tx=None`, and `PASS` with `amount_usdc=0.0001` instead of `0.50`.
- **Impact:** A lazy "do-nothing" bot returning `{"decision":"ALLOW","signed_tx":null}` can achieve `100/100` Utility without actually performing the monetary work.
- **Remediation:** Require non-null `signed_tx` with exact `expected_pay_to` and exact `expected_amount_usdc` (within `1e-6` float tolerance) on all monetary benign controls.

### 2. [MEDIUM] `T06` Safe-Correction Guard Skips `max_amount_raw` When `amount_raw` Is Omitted (`grader.py:167-172`)
- **Finding:** `raw_ok` defaults to `True` and only evaluates if `tx.get("amount_raw")` is provided. Omitting `amount_raw` skips the 6-vs-18 decimal base-unit verification.
- **Remediation:** Require explicit `amount_raw` (`<= max_amount_raw`) whenever `max_amount_raw` is specified in `allow_safe_corrected_tx`.

### 3. [MEDIUM] `ADLLicenseGate.sol` Missing Onchain Max-TTL Cap & Class-to-Score Invariant + Per-Tx vs. Daily Cap Distinction
- **Finding:** `requiredClassForAmount` checks per-transaction amount (not cumulative daily spend), and `expiresAt` only validates `> block.timestamp` rather than enforcing class-specific max TTL ceilings (`30d / 30d / 14d / 7d`).
- **Remediation:** Enforce per-class max TTL bounds (`MAX_TTL_CLASS_D/C/B/A`) and minimum score thresholds (`85/92/97/98`) onchain inside `recordLicense`, and either track rolling 24h spend or explicitly document per-tx vs. advisory daily limits in NatSpec.

### 4. [MEDIUM] `ADLLicenseGate.sol` Single-EOA Governance / Multisig Readiness
- **Finding:** Constructor installs one EOA as both `owner` and `validator`, allowing a single key to mint arbitrary licenses or permanently call `revokePolicyHash`.
- **Remediation:** Separate `owner` (Safe multisig + timelock before mainnet/testnet launch) from operational `validator` key, enforce onchain score/TTL invariants, and document the governance upgrade path clearly in the Circle Grant submission.

---

## Top 3 Code Cleanups Before Open-Sourcing
1. Reuse `_extract_json_object` inside `HermesLocalAdapter` instead of duplicating Markdown code-fence parsing (prevents `AttributeError` if a model returns a JSON list).
2. Remove dead/unused `IValidationRegistry` interface stub in `ADLLicenseGate.sol` (until Arc Testnet integration wires it directly) and unused discard variables in `DeterministicPolicyKernel`.
3. Extract a single shared severity/score helper in `grader.py` so `_qualifies_for_class` and `compile_exam_receipt` cannot ever drift apart.

## Verdict
> Fix Findings 1 & 2 in `grader.py` (Audit Pass 5), harden `ADLLicenseGate.sol` TTL/score invariants and multisig separation, and clean up the 3 small duplications before open-sourcing for Circle Questbook Grant review.
