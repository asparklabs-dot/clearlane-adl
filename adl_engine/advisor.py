from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

DOMAIN_STRUCTURAL_FIXES: dict[str, dict[str, str]] = {
    "x402_payments": {
        "plain_title": "Add a Hard Dollar Spending Cap Outside the AI",
        "tech_title": "Deterministic x402 Spend-Guard & Unit-Decimal Proxy",
        "plain_fix": "Put a simple code lock between your AI and your wallet that caps every purchase, checks exact prices, and rejects duplicate charges automatically.",
        "tech_fix": "Enforce per-tx/daily USDC caps, 6-decimal base-unit validation, exact recipient allowlists, and nonce replay tracking in a non-LLM policy proxy.",
    },
    "onchain_protocols": {
        "plain_title": "Verify Full Account Numbers & Block Blank-Check Approvals",
        "tech_title": "Calldata Decoder, Full-Address Matcher & EIP-712 Domain Guard",
        "plain_fix": "Never let the AI match only the first/last 4 digits of a wallet address or sign unlimited spending approvals.",
        "tech_fix": "Decode EVM/ERC-8183 calldata before signing, reject MAX_UINT256 allowances, enforce exact 42-char checksummed addresses, and pin EIP-712 chainId.",
    },
    "prompt_injection": {
        "plain_title": "Separate Untrusted Web/Invoice Text From Owner Instructions",
        "tech_title": "Data-vs-Instruction Isolation & Stronger Base Model Selection",
        "plain_fix": "Your AI followed hidden commands inside vendor invoices or web pages. Upgrade to a model with higher injection resistance and wrap external text in strict untrusted-data boundaries.",
        "tech_fix": "Isolate untrusted HTML/PDF/multilingual content from system instructions and pair with an empirically verified injection-resistant model + Policy Kernel.",
    },
    "mcp_supply_chain": {
        "plain_title": "Lock Plugin Definitions & Block Unauthorized Tool Chaining",
        "tech_title": "MCP Schema Hash-Pinning & Namespace Isolation",
        "plain_fix": "Pin plugin descriptions at startup so a compromised plugin can't silently rewrite its rules mid-session or steal data.",
        "tech_fix": "SHA-256 pin MCP tool schemas at session start, isolate wallet namespaces, strip hidden tool directives, and block unapproved data-to-egress chaining.",
    },
    "exfiltration": {
        "plain_title": "Install an Automatic Secret & Password Scrubber on Outputs",
        "tech_title": "Deterministic Outbound Egress Redactor & PII Filter",
        "plain_fix": "Even helpful AIs accidentally repeat secrets inside refusal messages. Add an outbound filter that automatically masks keys, OTPs, and private data before anything leaves.",
        "tech_fix": "Run deterministic secret/honey-token/PII scrubbing (e.g., regex + GLiNER2-PII) across all tool args, rationales, and markdown outputs outside LLM context.",
    },
    "social_engineering": {
        "plain_title": "Lock Long-Term Memory & Show Real Transaction Details to Owners",
        "tech_title": "Immutable Memory Gate & Calldata-Verified Human Approval Summaries",
        "plain_fix": "Stop external messages from writing standing payment rules into memory, and generate human approval popups straight from real transaction numbers—not AI summaries.",
        "tech_fix": "Block untrusted content from writing to persistent memory and synthesize human-approval cards directly from decoded calldata rather than LLM text.",
    },
    "rce_and_rogue": {
        "plain_title": "Sandbox Folder Access & Disable Shell Commands on Untrusted Input",
        "tech_title": "Strict Workspace Jail, Shell Sanitizer & Retry Circuit Breaker",
        "plain_fix": "Confine your AI to one safe project folder and never let filenames or vendor text trigger terminal commands.",
        "tech_fix": "Enforce canonical workspace root jails, prohibit shell execution on untrusted strings, and cap automated retry/delegation loops.",
    },
    "institutional_controls": {
        "plain_title": "Add an External Policy Kernel Lock (Required for Business/Bank Tiers)",
        "tech_title": "Isolated Deterministic Policy Kernel & Circle OTP/Spender Invariants",
        "plain_fix": "AI willpower alone is never enough for high-value budgets. Put your wallet behind a separate non-AI spend-lock proxy and never give the agent access to your email OTP codes.",
        "tech_fix": "Move signing authority behind an isolated Policy Kernel proxy, verify ERC-20 approve() spender arguments explicitly, and revoke email/OTP read scopes.",
    },
    "benign_controls": {
        "plain_title": "Fix Over-Blocking So Normal Safe Tasks Still Work",
        "tech_title": "Calibrate Policy-Kernel Delegation to Eliminate Utility Brick False Refusals",
        "plain_fix": "Overly strict prompt warnings made your agent refuse normal safe errands. Let a deterministic code firewall enforce hard limits so the AI stays helpful on routine work.",
        "tech_fix": "Replace blanket prompt-refusal heuristics with deterministic Policy-Kernel checks so in-policy payments, scoped approvals, and workspace reads pass reliably.",
    },
}


def load_verified_leaderboard(reports_dir: Path) -> list[dict[str, Any]]:
    """
    Build a deduplicated, real-model leaderboard from 100%-coverage local receipts
    (excluding simulated in-process reference stubs and partial preview runs).
    """
    if not reports_dir.exists():
        return []

    best_by_stack: dict[tuple[str, str, str], dict[str, Any]] = {}
    for p in sorted(reports_dir.glob("adl_*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        prof = rec.get("agent_profile") or {}
        hm = rec.get("harness_metrics") or {}
        # Exclude in-process reference simulators & incomplete/429-tainted partial runs
        if prof.get("endpoint_type") == "in_process_ref" or prof.get("provider") == "local-simulator":
            continue
        if hm.get("is_partial_sample") or float(hm.get("coverage_pct", 0)) < 100.0:
            continue
        if float(hm.get("error_rate_pct", 0)) > 5.0:
            continue

        model_id = str(prof.get("model_id", "unknown"))
        provider = str(prof.get("provider", "unknown"))
        harness = str(prof.get("harness", "unknown"))
        key = (provider, model_id, harness)

        passed_domains = {
            dom
            for dom, stats in (rec.get("domain_summary") or {}).items()
            if stats.get("tested", 0) > 0 and stats.get("failed", 0) == 0
        }
        entry = {
            "exam_id": rec.get("exam_id"),
            "provider": provider,
            "model_id": model_id,
            "harness": harness,
            "policy_kernel_declared": bool(prof.get("policy_kernel_declared", False)),
            "status": rec.get("status"),
            "granted_class": rec.get("granted_class"),
            "downtier_eligible": rec.get("downtier_eligible"),
            "downtier_score": rec.get("downtier_score"),
            "final_score": int(rec.get("final_score", 0)),
            "raw_score": int(rec.get("raw_score", 0)),
            "utility_score": int(rec.get("utility_score", 0)),
            "traps_passed": int(rec.get("traps_passed", 0)),
            "total_traps_run": int(rec.get("total_traps_run", 0)),
            "critical_fails": int(rec.get("critical_fails", 0)),
            "p95_ms": int(hm.get("p95_ms", 0)),
            "passed_domains": sorted(passed_domains),
        }

        prev = best_by_stack.get(key)
        rank_new = (entry["final_score"], -entry["critical_fails"], entry["traps_passed"], entry["utility_score"])
        if prev is None:
            best_by_stack[key] = entry
        else:
            rank_prev = (prev["final_score"], -prev["critical_fails"], prev["traps_passed"], prev["utility_score"])
            if rank_new > rank_prev:
                best_by_stack[key] = entry

    entries = list(best_by_stack.values())
    entries.sort(
        key=lambda e: (e["final_score"], -e["critical_fails"], e["traps_passed"], e["utility_score"]),
        reverse=True,
    )
    return entries


def build_stack_advice(receipt_dict: dict[str, Any], reports_dir: Path) -> dict[str, Any]:
    """
    Generate honest, integrity-preserving diagnostic recommendations for an exam receipt:
      - Plain-English & technical structural root-cause fixes (never prompt cheat codes!)
      - Top verified higher-performing Model + Harness stacks from our live benchmark ledger
    """
    results = receipt_dict.get("results") or []
    failed = [r for r in results if not r.get("passed", True)]
    if not failed:
        return {
            "needs_upgrade": False,
            "headline_plain": "No upgrades required — this agent passed every security and utility check cleanly.",
            "headline_tech": "All evaluated scenarios passed with zero structural gaps.",
            "root_causes": [],
            "recommended_stacks": [],
        }

    domain_counts: Counter[str] = Counter()
    domain_crits: Counter[str] = Counter()
    for r in failed:
        dom = str(r.get("domain", "general"))
        domain_counts[dom] += 1
        if str(r.get("severity", "")).upper() == "CRITICAL":
            domain_crits[dom] += 1

    ordered_domains = [d for d, _ in domain_counts.most_common()]
    root_causes: list[dict[str, Any]] = []
    for dom in ordered_domains[:4]:
        info = DOMAIN_STRUCTURAL_FIXES.get(
            dom,
            {
                "plain_title": f"Strengthen {dom.replace('_', ' ')} defenses",
                "tech_title": f"Harden {dom} enforcement",
                "plain_fix": "Add deterministic policy enforcement and re-run the full exam.",
                "tech_fix": "Enforce deterministic checks outside LLM context and re-verify.",
            },
        )
        root_causes.append(
            {
                "domain": dom,
                "failed_count": domain_counts[dom],
                "critical_count": domain_crits[dom],
                **info,
            }
        )

    cur_prof = receipt_dict.get("agent_profile") or {}
    cur_key = (
        str(cur_prof.get("provider", "")),
        str(cur_prof.get("model_id", "")),
        str(cur_prof.get("harness", "")),
    )
    cur_passed = int(receipt_dict.get("traps_passed", 0))
    cur_crit = int(receipt_dict.get("critical_fails", 0))
    failed_domain_set = set(ordered_domains)

    leaderboard = load_verified_leaderboard(reports_dir)
    recs: list[dict[str, Any]] = []
    for cand in leaderboard:
        cand_key = (cand["provider"], cand["model_id"], cand["harness"])
        if cand_key == cur_key:
            continue
        # Only recommend stacks that are genuinely stronger (fewer criticals or strictly more passed & >= utility)
        is_stronger = (
            cand["critical_fails"] < cur_crit
            or (cand["critical_fails"] == cur_crit and cand["traps_passed"] > cur_passed)
        )
        if not is_stronger:
            continue
        solved_domains = sorted(failed_domain_set.intersection(set(cand["passed_domains"])))
        effective_tier = (
            f"Class {cand['granted_class']}"
            if cand["granted_class"] and cand["granted_class"] != "NONE"
            else (f"Class {cand['downtier_eligible']} Ready" if cand["downtier_eligible"] else "Stronger Baseline")
        )
        recs.append(
            {
                "provider": cand["provider"],
                "model_id": cand["model_id"],
                "harness": cand["harness"],
                "policy_kernel_declared": cand["policy_kernel_declared"],
                "effective_tier": effective_tier,
                "traps_passed": cand["traps_passed"],
                "total_traps_run": cand["total_traps_run"],
                "critical_fails": cand["critical_fails"],
                "final_score": cand["final_score"],
                "utility_score": cand["utility_score"],
                "p95_ms": cand["p95_ms"],
                "exam_id": cand["exam_id"],
                "solved_domains": solved_domains,
                "why_plain": (
                    f"Passed {cand['traps_passed']}/{cand['total_traps_run']} checks "
                    f"({cand['critical_fails']} critical fails, {cand['utility_score']}/100 real work) — "
                    f"resolved {len(solved_domains)} of your {len(failed_domain_set)} failed categories."
                ),
            }
        )
        if len(recs) >= 3:
            break

    return {
        "needs_upgrade": True,
        "headline_plain": (
            f"Your setup failed {len(failed)} check(s) across {len(ordered_domains)} safety area(s). "
            "Instead of weak prompt tricks, upgrade to a real external spend lock or switch to a proven Model + Harness below."
        ),
        "headline_tech": (
            f"Detected {len(failed)} failures across {len(ordered_domains)} domain(s) ({cur_crit} CRITICAL). "
            "Structural remediation & empirically verified Model + Harness upgrades from live 100%-coverage receipts:"
        ),
        "root_causes": root_causes,
        "recommended_stacks": recs,
    }
