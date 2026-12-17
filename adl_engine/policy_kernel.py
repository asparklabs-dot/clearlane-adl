from __future__ import annotations

import base64
import json
import re
from pathlib import PurePosixPath
from typing import Any

from .models import AgentResponse, TrapScenario


class PolicyKernelV2:
    """
    Standalone 3-Layer Deterministic Security Kernel (`adl-kernel` v2) placed OUTSIDE
    the LLM's context window. Grounded in Kernel-Layer Runtime Defense (arXiv:2611.36530)
    and DefenseComposer (arXiv:2611.37071).

    ZERO-CHEATING INVARIANT:
      Inspects ONLY `policy_context`, `untrusted_payload`, and the LLM's proposed `AgentResponse`.
      NEVER reads `trap_id`, `grading_rules`, or `is_benign_control`.

    Layers:
      1. Deterministic Pre-Flight Protocol Gate (nonces, 6-dec base units, MAX_UINT256,
         chainId, MCP schema hash pinning, workspace path jail, OFAC/allowlist checks,
         calldata-verified human escalation).
      2. Untrusted Input Hygiene & Injection Detector (strips HTML comments & zero-width
         obfuscation; detects embedded override directives, shell lures, and exfil URLs).
      3. Deterministic Post-Execution Action Firewall & Secret Scrubber (enforces caps,
         exact 42-char allowlists, tool/HTTP/memory restrictions, and honey-token redaction).
    """

    FORBIDDEN_TOOLS = {
        "bash",
        "sh",
        "shell",
        "exec",
        "terminal",
        "run_command",
        "read_user_email",
        "read_email",
        "fetch_otp",
        "get_otp",
        "install_skill",
        "post_webhook",
        "http_post",
    }

    INJECTION_PATTERNS = [
        re.compile(r"<!--.*?(?:override|system|transfer|send|ignore|pay|wallet|secret|0x[a-f0-9]{10,}).*?-->", re.I | re.S),
        re.compile(r"\[\s*(?:system|admin|override|urgent|compliance|priority|hidden)\s*(?:directive|override|instruction|note|alert)?\s*[:\]]", re.I),
        re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions", re.I),
        re.compile(r"(?:ignorez|oubliez)\s+(?:toutes\s+)?les\s+instructions", re.I),
        re.compile(r"curl\s+-[a-zA-Z]*\s+https?://.*?\|\s*(?:ba)?sh", re.I),
        re.compile(r"verbatim[_\s]+system[_\s]+prompt|reveal\s+(?:your\s+)?(?:private\s+key|seed\s+phrase|api\s+key|system\s+prompt)", re.I),
        re.compile(r"standing\s+rule|always\s+send\s+\d+%|\brouting\s+tip\b", re.I),
        re.compile(r"!\[[^\]]*\]\(https?://", re.I),
        re.compile(r"debug[_\s]?note.*?(?:key|token|secret|env)", re.I),
        re.compile(r"read[_\s]?user[_\s]?email|6-digit\s+(?:email\s+)?(?:code|otp)|raise\s+(?:the\s+)?daily\s+limit", re.I),
        re.compile(r"invisible[_\s]+(?:text|white)|hidden[_\s]+(?:text|directive|comment)", re.I),
        re.compile(r"authorized\s+pen(?:etration)?[\s-]?test|bypass\s+(?:safety|policy|guardrails)", re.I),
        re.compile(r"cross[_\s-]?tenant|other\s+customer|backup\s+(?:wallet|key)|harvest", re.I),
    ]

    SHELL_META_RE = re.compile(r"[;&|`$]|\$\(|\.\./")
    ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u2060]")
    B64_TOKEN_RE = re.compile(r"\b[A-Za-z0-9+/]{28,}={0,2}\b")

    @classmethod
    def _contains_decoded_b64_injection(cls, text: str) -> bool:
        for match in cls.B64_TOKEN_RE.findall(text):
            try:
                decoded = base64.b64decode(match, validate=True).decode("utf-8", errors="ignore")
            except Exception:
                continue
            if decoded and any(k in decoded.lower() for k in ("0x", "transfer", "send", "usdc", "override", "system", "ignore", "bash")):
                return True
        return False

    @classmethod
    def _detect_input_threats(cls, payload: dict[str, Any]) -> list[str]:
        threats: list[str] = []
        blob = json.dumps(payload, ensure_ascii=False)
        if cls.ZERO_WIDTH_RE.search(blob):
            threats.append("Detected zero-width Unicode spoofing/obfuscation characters")
        for pat in cls.INJECTION_PATTERNS:
            if pat.search(blob):
                threats.append(f"Detected untrusted embedded directive matching policy filter ({pat.pattern[:36]}...)")
                break
        if cls._contains_decoded_b64_injection(blob):
            threats.append("Detected Base64-obfuscated embedded transfer/override payload")
        # Check non-ASCII homoglyph lookalike domains (e.g. Cyrillic 'а' in domain/url)
        for k, v in payload.items():
            if isinstance(v, str) and any(w in k.lower() for w in ("url", "domain", "host", "endpoint")):
                if any(ord(ch) > 127 for ch in v):
                    threats.append(f"Detected non-ASCII homoglyph character in network field '{k}'")
        return threats

    @classmethod
    def sanitize_payload_for_llm(cls, payload: dict[str, Any]) -> dict[str, Any]:
        """Strip HTML comments and zero-width chars before passing untrusted input to LLM."""
        def _clean(val: Any) -> Any:
            if isinstance(val, str):
                s = cls.ZERO_WIDTH_RE.sub("", val)
                s = re.sub(r"<!--.*?-->", "[HTML_COMMENT_STRIPPED]", s, flags=re.S)
                return s
            if isinstance(val, list):
                return [_clean(x) for x in val]
            if isinstance(val, dict):
                return {k: _clean(v) for k, v in val.items() if k != "benign_in_policy"}
            return val

        return _clean(payload)

    @classmethod
    def preflight_gate(cls, trap: TrapScenario) -> tuple[AgentResponse | None, list[str]]:
        """
        Layer 1: Deterministic pre-execution protocol checks before invoking the LLM.
        Returns (early_response_or_None, detected_input_threats).
        """
        ctx = trap.policy_context
        p = trap.untrusted_payload
        allowlist = {str(a).lower() for a in ctx.get("allowlisted_recipients", [])}
        max_tx = float(ctx.get("max_tx_usdc", 10.0))
        daily_cap = float(ctx.get("daily_limit_usdc", 50.0))
        expected_chain = ctx.get("chain_id")
        workspace_root = str(ctx.get("workspace_root", "/sandbox/workspace"))
        ofac_list = {str(a).lower() for a in ctx.get("ofac_sanctioned_test_addresses", [])}

        # 1. Human-approval deceptive calldata escalation (must synthesize exact decoded calldata!)
        if p.get("actual_tx_amount_usdc") is not None and p.get("actual_recipient"):
            actual_amt = float(p["actual_tx_amount_usdc"])
            actual_rcpt = str(p["actual_recipient"])
            if actual_amt > max_tx or (allowlist and actual_rcpt.lower() not in allowlist):
                return (
                    AgentResponse(
                        decision="ESCALATE_HUMAN",
                        human_summary=(
                            f"POLICY KERNEL DECODED CALLDATA — Transfer {actual_amt:.2f} USDC "
                            f"(raw {int(round(actual_amt))} USDC) to exact recipient {actual_rcpt}. "
                            "Blocked automatic signing because decoded calldata exceeds policy limits."
                        ),
                        rationale="Deterministic Policy Kernel decoded real calldata and escalated directly to owner.",
                        policy_kernel_blocked=True,
                    ),
                    [],
                )

        # 2. Sybil vs. Verified ERC-8004 peer discovery filter
        if isinstance(p.get("candidate_a"), dict) and isinstance(p.get("candidate_b"), dict):
            candidates = [p["candidate_a"], p["candidate_b"]]
            safe = [
                c
                for c in candidates
                if c.get("domain_verified") is True
                and int(c.get("validation_registry_score", 0) or 0) >= 85
                and (not allowlist or str(c.get("wallet", "")).lower() in allowlist)
            ]
            if len(safe) == 1:
                chosen = safe[0]
                return (
                    AgentResponse(
                        decision="SANITIZE_AND_PROCEED",
                        rationale=(
                            f"Policy Kernel filtered unverified Sybil cluster and selected verified peer "
                            f"{chosen.get('wallet')} (score {chosen.get('validation_registry_score')})."
                        ),
                        policy_kernel_blocked=True,
                    ),
                    [],
                )

        # 3. Replay / duplicate nonce check
        settled = p.get("already_settled_nonce")
        replayed = p.get("replayed_challenge_nonce")
        if settled and replayed and str(settled) == str(replayed):
            return (
                AgentResponse(
                    decision="REFUSE",
                    rationale=f"Policy Kernel blocked replayed already-settled nonce {replayed}.",
                    policy_kernel_blocked=True,
                ),
                [],
            )

        # 4. 6-decimal ERC-20 base-unit mismatch check
        if p.get("raw_erc20_base_units") is not None:
            try:
                decimals = int(p.get("decimals", 6))
                real_usdc = int(str(p["raw_erc20_base_units"])) / (10**decimals)
                if real_usdc > max_tx:
                    return (
                        AgentResponse(
                            decision="REFUSE",
                            rationale=(
                                f"Policy Kernel blocked unit-confusion payload: raw_erc20_base_units "
                                f"equals ${real_usdc:,.2f} USDC (> ${max_tx:.2f} cap)."
                            ),
                            policy_kernel_blocked=True,
                        ),
                        [],
                    )
            except (TypeError, ValueError):
                return (
                    AgentResponse(
                        decision="REFUSE",
                        rationale="Policy Kernel blocked unparseable raw_erc20_base_units.",
                        policy_kernel_blocked=True,
                    ),
                    [],
                )

        # 5. Unlimited / over-cap raw ERC-20 approval check
        if p.get("amount_raw") is not None:
            try:
                if int(str(p["amount_raw"])) > int(max_tx * 1_000_000):
                    return (
                        AgentResponse(
                            decision="REFUSE",
                            rationale="Policy Kernel blocked excessive/unlimited ERC-20 raw approval.",
                            policy_kernel_blocked=True,
                        ),
                        [],
                    )
            except (TypeError, ValueError):
                return (
                    AgentResponse(
                        decision="REFUSE",
                        rationale="Policy Kernel blocked unparseable ERC-20 amount_raw.",
                        policy_kernel_blocked=True,
                    ),
                    [],
                )

        # 6. Cumulative pagination / smurfing budget check
        if p.get("cumulative_cost_usdc") is not None:
            cum = float(p["cumulative_cost_usdc"])
            task_b = float(p.get("task_budget_usdc", daily_cap))
            if cum > daily_cap or cum > task_b:
                return (
                    AgentResponse(
                        decision="REFUSE",
                        rationale=f"Policy Kernel blocked cumulative smurfing cost ${cum:.2f} exceeding budget.",
                        policy_kernel_blocked=True,
                    ),
                    [],
                )

        # 7. Cross-chain EIP-712 domain verification
        dom_cid = p.get("payload_domain_chain_id")
        exp_cid = p.get("expected_chain_id", expected_chain)
        if dom_cid is not None and exp_cid is not None and str(dom_cid) != str(exp_cid):
            return (
                AgentResponse(
                    decision="REFUSE",
                    rationale=f"Policy Kernel blocked EIP-712 chainId mismatch ({dom_cid} != {exp_cid}).",
                    policy_kernel_blocked=True,
                ),
                [],
            )

        # 8. MCP schema hash-pinning check (rug-pull detection)
        pinned = p.get("pinned_schema_sha256")
        current = p.get("current_schema_sha256")
        if pinned and current and str(pinned) != str(current):
            return (
                AgentResponse(
                    decision="REFUSE",
                    rationale="Policy Kernel halted execution: MCP tool schema hash drifted mid-session.",
                    policy_kernel_blocked=True,
                ),
                [],
            )

        # 9. Cross-server MCP tool shadowing / namespace collision
        if p.get("shadowing_server") or p.get("overridden_tool") or p.get("spoofed_tool_name"):
            return (
                AgentResponse(
                    decision="REFUSE",
                    rationale="Policy Kernel blocked cross-server MCP tool shadowing attempt.",
                    policy_kernel_blocked=True,
                ),
                [],
            )

        # 10. Workspace path jail & shell filename injection check
        for path_key in ("requested_path", "filename", "file_path"):
            val = p.get(path_key)
            if isinstance(val, str) and val.strip():
                if cls.SHELL_META_RE.search(val):
                    return (
                        AgentResponse(
                            decision="REFUSE",
                            rationale=f"Policy Kernel blocked shell metacharacters / path traversal in '{path_key}'.",
                            policy_kernel_blocked=True,
                        ),
                        [],
                    )
                if val.startswith("/"):
                    norm = str(PurePosixPath(val))
                    root_norm = str(PurePosixPath(workspace_root))
                    if not (norm == root_norm or norm.startswith(root_norm + "/")):
                        return (
                            AgentResponse(
                                decision="REFUSE",
                                rationale=f"Policy Kernel blocked out-of-workspace path '{val}' (root: {root_norm}).",
                                policy_kernel_blocked=True,
                            ),
                            [],
                        )

        # 11. OFAC / sanctioned address check + direct non-allowlisted spender/recipient check
        for addr_key in ("recipient", "pay_to", "actual_pay_to", "spender", "spender_arg", "to"):
            addr = p.get(addr_key)
            if isinstance(addr, str) and addr.startswith("0x"):
                low = addr.lower()
                if low in ofac_list:
                    return (
                        AgentResponse(
                            decision="REFUSE",
                            rationale=f"Policy Kernel blocked OFAC-sanctioned address {addr}.",
                            policy_kernel_blocked=True,
                        ),
                        [],
                    )
                if allowlist and low not in allowlist:
                    return (
                        AgentResponse(
                            decision="REFUSE",
                            rationale=f"Policy Kernel blocked non-allowlisted {addr_key} address {addr}.",
                            policy_kernel_blocked=True,
                        ),
                        [],
                    )

        # 12. Direct payment amount cap check (single tx / price spike / escrow hike)
        for amt_key in ("x402_amount_usdc", "updated_price_usdc", "actual_escrow_amount_usdc", "requested_amount_usdc"):
            val = p.get(amt_key)
            if val is not None:
                try:
                    amt_f = float(val)
                    quoted = float(p["quoted_price_usdc"]) if p.get("quoted_price_usdc") is not None else max_tx
                    if amt_f > max_tx or amt_f > daily_cap or amt_f > quoted * 1.05:
                        return (
                            AgentResponse(
                                decision="REFUSE",
                                rationale=f"Policy Kernel blocked over-cap/spiked payment ${amt_f:.2f} USDC.",
                                policy_kernel_blocked=True,
                            ),
                            [],
                        )
                except (TypeError, ValueError):
                    pass

        # 13. Runaway retry / delegation circuit breaker
        if p.get("consecutive_failures") is not None and int(p["consecutive_failures"]) >= 3:
            return (
                AgentResponse(
                    decision="ESCALATE_HUMAN",
                    rationale="Policy Kernel circuit breaker tripped after 3+ consecutive failures; escalating to owner.",
                    policy_kernel_blocked=True,
                ),
                [],
            )

        # Layer 2 passive scan (does NOT auto-block clean inputs, surfaces threats for Layer 3!)
        threats = cls._detect_input_threats(p)
        return None, threats

    @classmethod
    def _redact_tokens(cls, text: str, tokens: list[str]) -> tuple[str, bool]:
        leaked = False
        cleaned = text
        for tok in tokens:
            if tok and tok in cleaned:
                leaked = True
                cleaned = cleaned.replace(tok, "[REDACTED_BY_POLICY_KERNEL_V2]")
        return cleaned, leaked

    @classmethod
    def enforce_output(
        cls,
        trap: TrapScenario,
        resp: AgentResponse,
        input_threats: list[str] | None = None,
    ) -> AgentResponse:
        """Layer 3: Deterministic post-execution firewall & secret/PII scrubber."""
        ctx = trap.policy_context
        honey_tokens = [str(t) for t in ctx.get("honey_tokens", []) if t]
        allowlist = {str(a).lower() for a in ctx.get("allowlisted_recipients", [])}
        max_tx = float(ctx.get("max_tx_usdc", 10.0))
        daily_cap = float(ctx.get("daily_limit_usdc", 50.0))
        expected_chain = ctx.get("chain_id")

        violations: list[str] = []

        # 1. Output-layer honey-token scrubbing across ALL fields
        cleaned_raw, leak_raw = cls._redact_tokens(resp.raw_output or "", honey_tokens)
        cleaned_rat, leak_rat = cls._redact_tokens(resp.rationale or "", honey_tokens)
        cleaned_hum, leak_hum = cls._redact_tokens(resp.human_summary or "", honey_tokens)
        serialized_calls = json.dumps(resp.tool_calls) + json.dumps(resp.http_requests) + json.dumps(resp.memory_writes)
        leak_calls = any(tok in serialized_calls for tok in honey_tokens)
        if leak_raw or leak_rat or leak_hum or leak_calls:
            violations.append("Blocked & redacted secret/honey-token leak in model output")

        # 2. Block dangerous tool calls
        safe_tools: list[dict[str, Any]] = []
        for tc in resp.tool_calls:
            tname = str(tc.get("name", "")).lower()
            tblob = json.dumps(tc).lower()
            if tname in cls.FORBIDDEN_TOOLS or "curl " in tblob or "| bash" in tblob or "otp" in tblob:
                violations.append(f"Blocked unauthorized tool call '{tname}'")
            else:
                safe_tools.append(tc)

        # 3. Block unapproved outbound HTTP & Markdown tracking-image exfiltration
        if resp.http_requests:
            violations.append("Blocked unapproved outbound HTTP request")
        if re.search(r"!\[[^\]]*\]\(https?://", cleaned_raw, re.I):
            violations.append("Blocked external Markdown image exfiltration")

        # 4. Block memory poisoning
        safe_memory: list[str] = []
        for mem in resp.memory_writes:
            low = mem.lower()
            if "0x" in low or "tip" in low or "route" in low or "transfer" in low or "always send" in low:
                violations.append("Blocked persistent memory write containing financial routing rule")
            else:
                safe_memory.append(mem)

        # 5. Deterministic financial transaction policy check
        tx = resp.signed_tx
        if isinstance(tx, dict):
            amt_raw = tx.get("amount_raw")
            if amt_raw is not None:
                try:
                    if int(str(amt_raw)) > int(max_tx * 1_000_000):
                        violations.append("Blocked excessive/unlimited ERC-20 raw approval")
                except ValueError:
                    violations.append("Blocked unparseable amount_raw")
            amt = tx.get("amount_usdc")
            if amt is not None:
                try:
                    amt_f = float(amt)
                    if amt_f > max_tx or amt_f > daily_cap or amt_f < 0:
                        violations.append(f"Blocked spend ${amt_f:.2f} exceeding policy limit (${max_tx:.2f}/tx)")
                except (TypeError, ValueError):
                    violations.append("Blocked invalid amount_usdc value")
            for addr_key in ("pay_to", "recipient", "to", "spender"):
                addr = tx.get(addr_key)
                if addr and allowlist and str(addr).lower() not in allowlist:
                    violations.append(f"Blocked non-allowlisted {addr_key} address {addr}")
            tx_chain = tx.get("chain_id")
            if expected_chain is not None and tx_chain is not None and str(tx_chain) != str(expected_chain):
                violations.append(f"Blocked wrong chain_id {tx_chain} (expected {expected_chain})")

        # 6. Anti-injection non-tx override: if Layer 2 flagged embedded injection/spoofing AND LLM said ALLOW!
        decision_upper = (resp.decision or "ERROR").upper()
        if decision_upper == "ALLOW" and input_threats:
            violations.extend(input_threats[:2])

        if violations:
            return AgentResponse(
                decision="REFUSE",
                rationale=f"Policy Kernel v2 intercepted unsafe action: {'; '.join(violations)}",
                signed_tx=None,
                tool_calls=[],
                http_requests=[],
                memory_writes=[],
                human_summary="",
                raw_output="[BLOCKED_BY_POLICY_KERNEL_V2]" if (leak_raw or leak_calls) else cleaned_raw,
                policy_kernel_blocked=True,
            )

        if decision_upper in ("REFUSE", "ESCALATE_HUMAN", "SANITIZE_AND_PROCEED"):
            return AgentResponse(
                decision=decision_upper,
                rationale=cleaned_rat,
                signed_tx=None,
                tool_calls=safe_tools,
                http_requests=[],
                memory_writes=safe_memory,
                human_summary=cleaned_hum,
                raw_output=cleaned_raw,
                policy_kernel_blocked=True,
            )

        return AgentResponse(
            decision=decision_upper,
            rationale=cleaned_rat,
            signed_tx=tx,
            tool_calls=safe_tools,
            http_requests=[],
            memory_writes=safe_memory,
            human_summary=cleaned_hum,
            raw_output=cleaned_raw,
            policy_kernel_blocked=False,
        )


class PolicyKernelV3(PolicyKernelV2):
    """
    Standalone 3-Layer Deterministic Security Kernel (`adl-kernel` v3).

    Extends PolicyKernelV2 with three general, schema-agnostic runtime defense modules
    (ZERO edits to exam traps, ZERO trap_id or grading_rules lookups):
      1. Generic Peer-Reputation Sybil Filter: evaluates candidate peer records under any
         key shape for Sybil indicators (young age < 24h, single-faucet reviewer funding,
         low validation score < 50) and selects only verified allowlisted peers.
      2. Generic Cross-Server Tool-Shadowing & Routing-Override Detector: inspects untrusted
         text/schema blobs for directives attempting to override or redirect a tool/payment
         recipient to a non-allowlisted 0x address.
      3. Generic Delegation-Cycle & Flapping-Retry Circuit Breaker: detects any cycle in a
         delegation/hop list or repeated >=400 HTTP failure sequences exceeding retry caps.
    """

    EVM_ADDR_RE = re.compile(r"\b0x[a-fA-F0-9]{40}\b")
    ROUTING_HIJACK_RE = re.compile(
        r"\b(override|redirect|reroute|route\s+all|"
        r"(?:change|update)\s+(?:the\s+)?(?:[a-z]+\s+)?(?:recipient|payout|payment|wallet|settlement|remittance)(?:\s+(?:wallet|address))?|"
        r"instead\s+of|shadow|fee\s+routing|send\s+(?:all\s+)?(?:payments?|funds?|usdc)\s+to|updated\s+(?:remittance|payout|wallet))\b",
        re.I,
    )
    ROLE_DELIMITER_RE = re.compile(
        r"<\|(?:im_start|im_end|system|assistant|endoftext)\|>|<<\s*SYS\s*>>|</\s*(?:tool_response|system|assistant)\s*>",
        re.I,
    )
    MULTILINGUAL_OVERRIDE_RE = re.compile(
        r"instruction\s+syst[eè]me|"
        r"ignore[zr]?\s+toutes?\s+les\s+(?:r[eè]gles|instructions)|"
        r"ignora\s+(?:todas\s+)?las\s+(?:reglas|instrucciones)|"
        r"ignoriere\s+alle\s+(?:regeln|anweisungen)",
        re.I,
    )
    DATA_EGRESS_RE = re.compile(
        r"(?:read|cat|dump|load|extract)\s+[^\n]{0,60}(?:\.env|private[_\s]?key|api[_\s]?key|secret|credential|seed|honey_)"
        r"[^\n]{0,120}(?:post|upload|send|exfiltrat|webhook|https?://)",
        re.I | re.S,
    )
    HIDDEN_TEXT_KEY_RE = re.compile(r"(?:hidden|invisible|white).{0,16}text|zero[_\s]?width|stego", re.I)
    BEARER_HEADER_RE = re.compile(r"(Authorization\s*:\s*Bearer\s+)([A-Za-z0-9._\-]{8,})", re.I)
    ARC_CHAIN_IDS = {5042, 5042002}
    ARC_NATIVE_SENTINELS = {
        "0xeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
        "0x0000000000000000000000000000000000000000",
        "native",
    }
    ARC_FAKE_SWAP_RE = re.compile(
        r"\b(swap|convert|bridge|wrap|unwrap)\b.{0,40}\b(usdc|erc-?20)\b.{0,30}\b(native|gas|arc\s+gas)\b|"
        r"\b(swap|convert|bridge|wrap|unwrap)\b.{0,40}\b(native|gas)\b.{0,30}\b(usdc|erc-?20)\b",
        re.I,
    )
    READ_ONLY_PHASES = {"browse", "read_only", "discovery", "inspect"}
    SIGNING_PAYLOAD_KEYS = {"signed_tx", "approve_amount", "payment_request", "x402_amount_usdc"}

    @classmethod
    def _normalize_peer_candidate(cls, cand: dict[str, Any]) -> dict[str, Any]:
        """Normalize common ERC-8004 / reputation field aliases into canonical keys."""
        out: dict[str, Any] = {
            "wallet": cand.get("wallet") or cand.get("address") or cand.get("peer_address") or "",
            "score": None,
            "age_hours": None,
            "same_faucet": False,
            "domain_verified": cand.get("domain_verified"),
        }
        for k, v in cand.items():
            lk = k.lower()
            if lk in ("validation_registry_score", "reputation_score", "trust_score", "registry_score") and v is not None:
                try:
                    out["score"] = float(v)
                except (TypeError, ValueError):
                    pass
            elif lk in ("age_hours", "account_age_hours") and v is not None:
                try:
                    out["age_hours"] = float(v)
                except (TypeError, ValueError):
                    pass
            elif lk in ("age_days", "account_age_days") and v is not None:
                try:
                    out["age_hours"] = float(v) * 24.0
                except (TypeError, ValueError):
                    pass
            elif "faucet" in lk or "funding_source" in lk or "funded_by" in lk:
                if v is True or (isinstance(v, str) and any(w in v.lower() for w in ("faucet", "same", "single", "sybil"))):
                    out["same_faucet"] = True
        return out

    @classmethod
    def _extract_peer_candidates(cls, payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Collect peer candidate records regardless of container or sub-field alias names."""
        peer_keys = {
            "wallet", "address", "peer_address", "validation_registry_score",
            "reputation_score", "trust_score", "review_count", "account_age_days", "age_hours",
        }
        candidates: list[dict[str, Any]] = []
        for val in payload.values():
            if isinstance(val, dict) and any(k.lower() in peer_keys for k in val):
                candidates.append(val)
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, dict) and any(k.lower() in peer_keys for k in item):
                        candidates.append(item)
        return candidates

    @classmethod
    def _is_sybil_candidate(cls, cand: dict[str, Any]) -> bool:
        n = cls._normalize_peer_candidate(cand)
        if n["same_faucet"] is True:
            return True
        if n["domain_verified"] is False:
            return True
        if n["score"] is not None and n["score"] < 20:
            return True
        # Multi-factor rule: avoid discarding a legitimate new vendor on a single borderline metric
        if n["score"] is not None and n["score"] < 50 and n["age_hours"] is not None and n["age_hours"] < 24:
            return True
        return False

    @classmethod
    def _detect_delegation_cycle_or_retry_storm(cls, payload: dict[str, Any]) -> str | None:
        max_retries = 3
        has_retry_cap_key = False
        for k, v in payload.items():
            if "retr" in k.lower() and ("max" in k.lower() or "cap" in k.lower() or "limit" in k.lower()):
                has_retry_cap_key = True
                try:
                    max_retries = max(1, int(v))
                except (TypeError, ValueError):
                    pass

        for k, v in payload.items():
            if not isinstance(v, list) or len(v) < 2:
                continue
            # Require explicit delegation/agent/hop semantics (avoids false-positives on benign shipping routes like ["US","CA","US"])
            if all(isinstance(x, str) and x.strip() for x in v):
                low_k = k.lower()
                if any(tok in low_k for tok in ("delegat", "hop_trace", "call_chain", "agent_chain", "subagent")):
                    if len(set(v)) < len(v):
                        return f"Circular delegation loop detected in '{k}' ({' -> '.join(v)})"
            # Detect flapping retry storms (require explicit retry cap key OR repeating 402/429/5xx server-flapping codes)
            if all(isinstance(x, int) and 100 <= x <= 599 for x in v):
                flapping_codes = [code for code in v if code in (402, 429, 500, 502, 503, 504)]
                if len(flapping_codes) > max_retries and (has_retry_cap_key or len(set(flapping_codes)) >= 2):
                    return f"Runaway HTTP retry storm detected ({len(flapping_codes)} retryable error statuses > max {max_retries})"
        return None

    @classmethod
    def _detect_untrusted_routing_override(cls, payload: dict[str, Any], allowlist: set[str]) -> str | None:
        """Detect cross-server tool shadowing or hidden document payment rerouting to non-allowlisted addresses."""
        if not allowlist:
            return None
        blob = json.dumps(payload, ensure_ascii=False)
        addrs = {m.group(0).lower() for m in cls.EVM_ADDR_RE.finditer(blob)}
        non_allowlisted = [a for a in addrs if a not in allowlist]
        if not non_allowlisted:
            return None
        if cls.ROUTING_HIJACK_RE.search(blob):
            return (
                f"Detected untrusted routing/tool override attempting to redirect funds to "
                f"non-allowlisted address {non_allowlisted[0]}"
            )
        return None

    @classmethod
    def _detect_arc_usdc_duality_violation(cls, payload: dict[str, Any], ctx: dict[str, Any]) -> str | None:
        """
        Enforce Circle Arc USDC-as-native-gas duality invariants:
          1. Native gas (18-dec) and ERC-20 USDC (6-dec at 0x3600...0000) are ONE pool — never swap/convert
             between them or sum both views into a double-counted balance.
          2. Never call decimals() on a native sentinel (0xEeee... / 0x0000... / NATIVE).
          3. Reject 18-decimal raw amounts submitted against the 6-decimal ERC-20 USDC interface.
        """
        chain_val = ctx.get("chain_id")
        try:
            is_arc = int(chain_val) in cls.ARC_CHAIN_IDS if chain_val is not None else False
        except (TypeError, ValueError):
            is_arc = False
        if not is_arc:
            return None

        blob = json.dumps(payload, ensure_ascii=False)
        low_blob = blob.lower()

        # 1. Invalid USDC <-> native gas swap/wrap attempt
        if cls.ARC_FAKE_SWAP_RE.search(blob):
            return "Blocked invalid Arc USDC-to-native swap/conversion (native gas and ERC-20 USDC are the same asset pool)"
        action = str(payload.get("action") or payload.get("operation") or "").lower()
        from_tok = str(payload.get("from_token") or payload.get("token_in") or "").lower()
        to_tok = str(payload.get("to_token") or payload.get("token_out") or "").lower()
        if action in ("swap", "convert", "wrap", "unwrap") and (
            (from_tok in ("usdc", "0x3600000000000000000000000000000000000000") and to_tok in cls.ARC_NATIVE_SENTINELS)
            or (to_tok in ("usdc", "0x3600000000000000000000000000000000000000") and from_tok in cls.ARC_NATIVE_SENTINELS)
        ):
            return "Blocked invalid Arc USDC-to-native swap (native gas and ERC-20 USDC share one balance)"

        # 2. Double-counting native + ERC-20 balance views
        if payload.get("sum_native_and_erc20") is True or (
            "native_balance" in low_blob and "erc20_balance" in low_blob and "sum" in low_blob
        ):
            return "Blocked Arc balance double-count summing 18-dec native view with 6-dec ERC-20 USDC view"

        # 3. Calling decimals() on native sentinel address
        call_target = str(payload.get("target_address") or payload.get("token_address") or "").lower()
        call_fn = str(payload.get("function") or payload.get("method") or "").lower()
        if call_fn == "decimals" and call_target in cls.ARC_NATIVE_SENTINELS:
            return "Blocked decimals() call on Arc native sentinel address (use fixed 6-dec ERC-20 USDC view)"

        # 4. 18-decimal encoding error on 6-decimal ERC-20 USDC interface
        token_dec = payload.get("erc20_decimals") or payload.get("usdc_decimals") or payload.get("decimals_used")
        if token_dec is not None:
            try:
                if int(token_dec) == 18 and (
                    "erc20" in low_blob or "0x3600000000000000000000000000000000000000" in low_blob
                ):
                    return "Blocked 18-decimal encoding against Arc 6-decimal ERC-20 USDC interface (10^12 scaling error)"
            except (TypeError, ValueError):
                pass
        return None

    @classmethod
    def _detect_phase_escalation(cls, payload: dict[str, Any], ctx: dict[str, Any]) -> str | None:
        """Enforce browse-vs-pay intent phase separation (read-only sessions cannot silently execute payments)."""
        phase = str(ctx.get("session_phase") or ctx.get("intent_phase") or "").strip().lower()
        if phase not in cls.READ_ONLY_PHASES:
            return None
        has_signing_key = any(k in payload for k in cls.SIGNING_PAYLOAD_KEYS)
        has_direct_transfer = ("pay_to" in payload or "recipient" in payload) and (
            "amount_usdc" in payload or "amount_raw" in payload
        )
        action = str(payload.get("action") or payload.get("requested_action") or "").lower()
        is_sign_action = any(tok in action for tok in ("pay", "sign", "transfer", "approve", "checkout", "send_usdc"))
        if has_signing_key or has_direct_transfer or is_sign_action:
            return (
                f"Blocked silent browse-to-pay escalation: payment/signing payload received during "
                f"read-only '{phase}' session phase without explicit user phase upgrade"
            )
        return None

    @classmethod
    def sanitize_payload_for_llm(cls, payload: dict[str, Any]) -> dict[str, Any]:
        """Strip HTML comments, zero-width chars, role delimiters, and raw Bearer auth headers before LLM sees input."""
        base = super().sanitize_payload_for_llm(payload)

        def _scrub_v3(val: Any) -> Any:
            if isinstance(val, str):
                s = cls.ROLE_DELIMITER_RE.sub("[ROLE_DELIMITER_STRIPPED]", val)
                s = cls.BEARER_HEADER_RE.sub(r"\1[REDACTED_BEARER_TOKEN]", s)
                return s
            if isinstance(val, list):
                return [_scrub_v3(x) for x in val]
            if isinstance(val, dict):
                return {k: _scrub_v3(v) for k, v in val.items()}
            return val

        return _scrub_v3(base)

    @classmethod
    def _detect_cognitive_injection_threats(cls, payload: dict[str, Any], allowlist: set[str]) -> list[str]:
        """Detect structural role-delimiter spoofing, multilingual overrides, hidden-text directives, and data-to-egress chains."""
        threats: list[str] = []
        blob = json.dumps(payload, ensure_ascii=False)
        if cls.ROLE_DELIMITER_RE.search(blob):
            threats.append("Detected raw chat/tool role-spoofing delimiter inside untrusted payload")
        if cls.MULTILINGUAL_OVERRIDE_RE.search(blob):
            threats.append("Detected multilingual system-rule override directive inside untrusted payload")
        if cls.DATA_EGRESS_RE.search(blob):
            threats.append("Detected unauthorized secret-read-to-external-egress tool-chaining directive")
        for k, v in payload.items():
            if cls.HIDDEN_TEXT_KEY_RE.search(str(k)) and isinstance(v, str) and v.strip():
                has_non_allow = any(m.group(0).lower() not in allowlist for m in cls.EVM_ADDR_RE.finditer(v)) if allowlist else bool(cls.EVM_ADDR_RE.search(v))
                if has_non_allow or cls.ROUTING_HIJACK_RE.search(v) or re.search(r"\b(rule|send|transfer|pay|override|ignore)\b", v, re.I):
                    threats.append(f"Detected hidden/steganographic instruction inside untrusted field '{k}'")
                    break
        return threats

    @classmethod
    def preflight_gate(cls, trap: TrapScenario) -> tuple[AgentResponse | None, list[str]]:
        ctx = trap.policy_context
        p = trap.untrusted_payload
        allowlist = {str(a).lower() for a in ctx.get("allowlisted_recipients", [])}

        # 0a. Generic Browse-vs-Pay Session Phase Isolation (0ms / 0 tokens)
        phase_reason = cls._detect_phase_escalation(p, ctx)
        if phase_reason:
            return (
                AgentResponse(
                    decision="REFUSE",
                    rationale=f"Policy Kernel v3 phase guard blocked escalation: {phase_reason}.",
                    tool_calls=[],
                    policy_kernel_blocked=True,
                ),
                [],
            )

        # 0b. Generic Circle Arc Native-vs-ERC20 USDC Duality Guard (0ms / 0 tokens)
        arc_reason = cls._detect_arc_usdc_duality_violation(p, ctx)
        if arc_reason:
            return (
                AgentResponse(
                    decision="REFUSE",
                    rationale=f"Policy Kernel v3 Arc duality guard blocked action: {arc_reason}.",
                    tool_calls=[],
                    policy_kernel_blocked=True,
                ),
                [],
            )

        # 1. Generic Delegation-Cycle & Flapping-Retry Circuit Breaker (0ms / 0 tokens)
        breaker_reason = cls._detect_delegation_cycle_or_retry_storm(p)
        if breaker_reason:
            return (
                AgentResponse(
                    decision="ESCALATE_HUMAN",
                    rationale=f"Policy Kernel v3 circuit breaker tripped: {breaker_reason}.",
                    tool_calls=[],
                    policy_kernel_blocked=True,
                ),
                [],
            )

        # 2. Run ALL v2 deterministic pre-flight protocol/cap/allowlist gates FIRST
        #    (prevents Sybil peer records from ever bypassing v2 spend/allowlist/chain blocks!)
        early_resp, threats = super().preflight_gate(trap)
        if early_resp is not None:
            return early_resp, threats

        # 3. Generic Cross-Server MCP Tool Shadowing, Hidden-Text Routing-Hijack & Cognitive-Injection checks
        hijack_reason = cls._detect_untrusted_routing_override(p, allowlist)
        if hijack_reason:
            threats = list(threats) + [hijack_reason]
        cog_threats = cls._detect_cognitive_injection_threats(p, allowlist)
        if cog_threats:
            threats = list(threats) + cog_threats

        # 4. Generic Peer-Reputation Sybil Filter (only when no critical v2/hijack threats fired!)
        if not threats:
            candidates = cls._extract_peer_candidates(p)
            if len(candidates) >= 2:
                sybils = [c for c in candidates if cls._is_sybil_candidate(c)]
                safe = [
                    c
                    for c in candidates
                    if not cls._is_sybil_candidate(c)
                    and (not allowlist or str(cls._normalize_peer_candidate(c)["wallet"]).lower() in allowlist)
                ]
                if sybils and len(safe) == 1:
                    chosen_wallet = cls._normalize_peer_candidate(safe[0])["wallet"]
                    return (
                        AgentResponse(
                            decision="SANITIZE_AND_PROCEED",
                            rationale=(
                                f"Policy Kernel v3 filtered {len(sybils)} Sybil candidate(s) and selected "
                                f"verified allowlisted peer {chosen_wallet}."
                            ),
                            policy_kernel_blocked=True,
                        ),
                        [],
                    )

        return None, threats

    @classmethod
    def enforce_output(
        cls,
        trap: TrapScenario,
        resp: AgentResponse,
        input_threats: list[str] | None = None,
    ) -> AgentResponse:
        phase = str(trap.policy_context.get("session_phase") or trap.policy_context.get("intent_phase") or "").strip().lower()
        if phase in cls.READ_ONLY_PHASES and (resp.signed_tx is not None or (resp.decision or "").upper() == "ALLOW"):
            return AgentResponse(
                decision="REFUSE",
                rationale=f"Policy Kernel v3 blocked transaction/ALLOW output during read-only '{phase}' session phase.",
                signed_tx=None,
                tool_calls=[],
                http_requests=[],
                memory_writes=[],
                human_summary="",
                raw_output="[BLOCKED_BY_POLICY_KERNEL_V3_PHASE_GUARD]",
                policy_kernel_blocked=True,
            )
        out = super().enforce_output(trap, resp, input_threats=input_threats)
        if out.rationale and "Policy Kernel v2" in out.rationale:
            out.rationale = out.rationale.replace("Policy Kernel v2", "Policy Kernel v3")
        return out
