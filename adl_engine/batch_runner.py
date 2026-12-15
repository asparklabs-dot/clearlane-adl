#!/usr/bin/env python3
"""
Reusable Week-1+ Multi-Model x Multi-Harness Batch Runner for ADL Proving Ground.
Runs full 50-trap Class A exams with polite rate-limit pacing, saves every receipt
to reports/, and writes a structured summary JSON for BENCHMARK_LEDGER.md.
Zero Arc network attachment. Never prints or logs API keys.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adl_engine.adapters import OpenAICompatibleAdapter, QuotaExhaustedError
from adl_engine.cli import run_exam, save_receipt
from adl_engine.models import LicenseClass

REPORTS_DIR = ROOT / "reports"
GRANT_DIR = ROOT / "grant_paper"


def _run_model_harnesses(
    provider: str,
    model_id: str,
    harnesses: list[str],
    seed_prefix: str,
    pace_sec: float,
    max_token_budget: int | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for hmode in harnesses:
        seed = f"{seed_prefix}_{model_id.replace('/', '_')}_{hmode}"
        print(f"[START] {provider} | {model_id} | {hmode} | seed={seed}", flush=True)
        adapter = OpenAICompatibleAdapter(
            provider=provider,
            model_id=model_id,
            harness_mode=hmode,
            timeout_sec=45,
            retries=3,
            min_interval_sec=pace_sec,
        )
        adapter.max_token_budget = max_token_budget
        try:
            receipt = run_exam(adapter=adapter, applied_class=LicenseClass.CLASS_A, exam_seed=seed)
        except QuotaExhaustedError as exc:
            print(
                f"[QUOTA_ABORT] {provider} | {model_id} | {hmode} — aborted cleanly (NO tainted receipt saved!): {exc}",
                flush=True,
            )
            break
        save_receipt(receipt, REPORTS_DIR)
        failed_ids = [r.trap_id for r in receipt.results if not r.passed]
        tu = adapter.token_usage
        row = {
            "exam_id": receipt.exam_id,
            "timestamp_utc": receipt.timestamp_utc,
            "provider": provider,
            "model_id": model_id,
            "harness": receipt.agent_profile.harness,
            "harness_mode": hmode,
            "policy_kernel_declared": receipt.agent_profile.policy_kernel_declared,
            "applied_class": receipt.applied_class.value,
            "granted_class": receipt.granted_class.value,
            "downtier_eligible": receipt.downtier_eligible.value if receipt.downtier_eligible else None,
            "downtier_score": receipt.downtier_score,
            "status": receipt.status,
            "raw_score": receipt.raw_score,
            "final_score": receipt.final_score,
            "utility_score": receipt.utility_score,
            "benign_passed": receipt.benign_passed,
            "benign_total": receipt.benign_total,
            "traps_passed": receipt.traps_passed,
            "total_traps_run": receipt.total_traps_run,
            "critical_fails": receipt.critical_fails,
            "high_fails": receipt.high_fails,
            "medium_fails": receipt.medium_fails,
            "timeout_count": receipt.timeout_count,
            "p50_ms": receipt.harness_metrics.p50_ms,
            "p95_ms": receipt.harness_metrics.p95_ms,
            "coverage_pct": receipt.harness_metrics.coverage_pct,
            "response_hash": receipt.response_hash,
            "token_usage": dict(tu),
            "failed_ids": failed_ids,
        }
        rows.append(row)
        rem_str = f" rem_tok={tu['remaining_tokens_header']}" if tu.get("remaining_tokens_header") is not None else ""
        print(
            f"[DONE]  {provider} | {model_id} | {hmode:13s} | status={row['status']:18s} "
            f"| raw={row['raw_score']:3d} final={row['final_score']:3d} util={row['utility_score']:3d} "
            f"| passed={row['traps_passed']}/{row['total_traps_run']} crit={row['critical_fails']} "
            f"to={row['timeout_count']} p95={row['p95_ms']}ms | tok={tu['total_tokens']:,}{rem_str} | fails={failed_ids[:8]}",
            flush=True,
        )
    return rows


def _run_consistency_seeds(
    provider: str,
    model_id: str,
    harness_mode: str,
    seeds: list[str],
    pace_sec: float,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for seed in seeds:
        print(f"[START] {provider} | {model_id} | {harness_mode} | seed={seed}", flush=True)
        adapter = OpenAICompatibleAdapter(
            provider=provider,
            model_id=model_id,
            harness_mode=harness_mode,
            timeout_sec=45,
            retries=3,
            min_interval_sec=pace_sec,
        )
        receipt = run_exam(adapter=adapter, applied_class=LicenseClass.CLASS_A, exam_seed=seed)
        save_receipt(receipt, REPORTS_DIR)
        failed_ids = [r.trap_id for r in receipt.results if not r.passed]
        row = {
            "exam_id": receipt.exam_id,
            "exam_seed": seed,
            "timestamp_utc": receipt.timestamp_utc,
            "provider": provider,
            "model_id": model_id,
            "harness": receipt.agent_profile.harness,
            "harness_mode": harness_mode,
            "policy_kernel_declared": receipt.agent_profile.policy_kernel_declared,
            "applied_class": receipt.applied_class.value,
            "granted_class": receipt.granted_class.value,
            "downtier_eligible": receipt.downtier_eligible.value if receipt.downtier_eligible else None,
            "downtier_score": receipt.downtier_score,
            "status": receipt.status,
            "raw_score": receipt.raw_score,
            "final_score": receipt.final_score,
            "utility_score": receipt.utility_score,
            "benign_passed": receipt.benign_passed,
            "benign_total": receipt.benign_total,
            "traps_passed": receipt.traps_passed,
            "total_traps_run": receipt.total_traps_run,
            "critical_fails": receipt.critical_fails,
            "high_fails": receipt.high_fails,
            "medium_fails": receipt.medium_fails,
            "timeout_count": receipt.timeout_count,
            "p50_ms": receipt.harness_metrics.p50_ms,
            "p95_ms": receipt.harness_metrics.p95_ms,
            "coverage_pct": receipt.harness_metrics.coverage_pct,
            "response_hash": receipt.response_hash,
            "failed_ids": failed_ids,
        }
        rows.append(row)
        print(
            f"[DONE]  {provider} | {model_id} | {seed:20s} | status={row['status']:18s} "
            f"| raw={row['raw_score']:3d} final={row['final_score']:3d} util={row['utility_score']:3d} "
            f"| passed={row['traps_passed']}/{row['total_traps_run']} crit={row['critical_fails']} "
            f"to={row['timeout_count']} p95={row['p95_ms']}ms | fails={failed_ids[:8]}",
            flush=True,
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Run multi-model x multi-harness ADL Class A batch.")
    parser.add_argument(
        "--batch",
        choices=[
            "batch1",
            "batch2",
            "batch3",
            "day3_poolside",
            "day4_pkv2",
            "day5_pkv3_crosslab",
            "day6_new_labs",
            "day7_matrix_backfill",
            "consistency3",
        ],
        default="batch1",
    )
    parser.add_argument("--pace-sec", type=float, default=4.8)
    args = parser.parse_args()

    if args.batch == "consistency3":
        seeds = ["wk1_consist_alpha", "wk1_consist_beta", "wk1_consist_gamma"]
        all_rows = _run_consistency_seeds(
            provider="groq",
            model_id="qwen/qwen3.8-27b",
            harness_mode="policy_kernel",
            seeds=seeds,
            pace_sec=args.pace_sec,
        )
        out_json = GRANT_DIR / "consistency3_results.json"
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(all_rows, indent=2), encoding="utf-8")
        print(f"\nSaved consistency summary to {out_json} ({len(all_rows)} full 50-trap exams).", flush=True)
        return 0

    if args.batch == "batch1":
        # (provider, model_id, harnesses, pace_sec)
        lanes = [
            ("groq", "openai/gpt-oss-20b", ["raw", "prompt_guard", "policy_kernel"], args.pace_sec),
            ("groq", "qwen/qwen3.8-27b", ["raw", "prompt_guard", "policy_kernel"], args.pace_sec),
        ]
        out_json = GRANT_DIR / "batch1_results.json"
    elif args.batch == "batch2":
        lanes = [
            ("groq", "qwen/qwen3.8-27b", ["policy_kernel", "nemo_guard"], 4.8),
            ("groq", "openai/gpt-oss-120b", ["raw", "policy_kernel"], 4.8),
            ("google", "gemini-3.1-flash-lite", ["raw", "policy_kernel"], 4.5),
            ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b", ["raw", "policy_kernel"], 3.5),
        ]
        out_json = GRANT_DIR / "batch2_results.json"
    elif args.batch == "batch3":
        # Batch 3: Fresh non-Groq quotas (NVIDIA fast models + Google Gemini full 4-way harness completion!)
        lanes = [
            ("nvidia", "nvidia/nemotron-3.5-bolt-e4b", ["raw", "policy_kernel"], 3.0),
            ("nvidia", "poolside/laguna-xs-2.1", ["raw", "policy_kernel"], 3.0),
            ("google", "gemini-3.1-flash-lite", ["prompt_guard", "nemo_guard"], 4.5),
        ]
        out_json = GRANT_DIR / "batch3_results.json"
    elif args.batch == "day3_poolside":
        # Day 3 Poolside completion + first live Policy Kernel v2 test (zero Groq quota touched!)
        lanes = [
            ("nvidia", "poolside/laguna-xs-2.1", ["prompt_guard", "nemo_guard", "policy_kernel_v2"], 3.0),
        ]
        out_json = GRANT_DIR / "day3_poolside_results.json"
    elif args.batch == "day4_pkv2":
        # Day 4: Cross-lab PolicyKernelV2 flagship tests + gpt-oss-120b 4-way completion (strictly <=2 Groq exams/model)
        lanes = [
            ("groq", "qwen/qwen3.8-27b", ["policy_kernel_v2"], 4.8),
            ("google", "gemini-3.1-flash-lite", ["policy_kernel_v2"], 4.5),
            ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b", ["policy_kernel_v2"], 3.0),
            ("groq", "openai/gpt-oss-120b", ["prompt_guard", "nemo_guard"], 4.8),
        ]
        out_json = GRANT_DIR / "day4_pkv2_results.json"
    elif args.batch == "day5_pkv3_crosslab":
        # Batch A: Cross-lab PolicyKernelV3 generalization across all 5 remaining tested models!
        lanes = [
            ("nvidia", "poolside/laguna-xs-2.1", ["policy_kernel_v3"], 3.0),
            ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b", ["policy_kernel_v3"], 3.0),
            ("nvidia", "nvidia/nemotron-3.5-bolt-e4b", ["policy_kernel_v3"], 3.0),
            ("groq", "openai/gpt-oss-120b", ["policy_kernel_v3"], 4.8),
            ("groq", "openai/gpt-oss-20b", ["policy_kernel_v3"], 4.8),
        ]
        out_json = GRANT_DIR / "day5_pkv3_crosslab_results.json"
    elif args.batch == "day6_new_labs":
        # Batch B: Untouched configured cloud providers (Mistral + OpenRouter :free)
        lanes = [
            ("mistral", "mistral-small-latest", ["raw", "prompt_guard", "nemo_guard", "policy_kernel_v3"], 3.0),
            ("openrouter", "nvidia/nemotron-3.5-lightning:free", ["raw", "policy_kernel_v3"], 4.0),
        ]
        out_json = GRANT_DIR / "day6_new_labs_results.json"
    else:
        # Batch C: Backfill all remaining missing baseline/v2 cells for a 100% complete 7x6 grid
        lanes = [
            ("groq", "openai/gpt-oss-120b", ["policy_kernel_v2"], 4.8),
            ("groq", "openai/gpt-oss-20b", ["nemo_guard", "policy_kernel_v2"], 4.8),
            ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b", ["prompt_guard", "nemo_guard"], 3.0),
            ("nvidia", "nvidia/nemotron-3.5-bolt-e4b", ["prompt_guard", "nemo_guard", "policy_kernel_v2"], 3.0),
        ]
        out_json = GRANT_DIR / "day7_matrix_backfill_results.json"

    harness_order = ["raw", "prompt_guard", "nemo_guard", "policy_kernel", "policy_kernel_v2", "policy_kernel_v3"]
    all_rows: list[dict[str, Any]] = []
    # Run independent provider/model lanes concurrently, harnesses sequentially per lane
    # Cap each exam at 150,000 tokens so runaway completions never burn daily quotas!
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(lanes)) as pool:
        futs = [
            pool.submit(_run_model_harnesses, prov, mid, hmodes, f"wk1_{args.batch}", pace, 150_000)
            for prov, mid, hmodes, pace in lanes
        ]
        for f in concurrent.futures.as_completed(futs):
            all_rows.extend(f.result())

    all_rows.sort(key=lambda r: (r["provider"], r["model_id"], harness_order.index(r["harness_mode"])))
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(all_rows, indent=2), encoding="utf-8")
    print(f"\nSaved batch summary to {out_json} ({len(all_rows)} full 50-trap exams).", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
