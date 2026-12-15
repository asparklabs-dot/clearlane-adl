#!/usr/bin/env python3
"""3-Seed Metamorphic Consistency Run for ADL Grant Paper (Zero Arc Attachment).

Runs groq:qwen/qwen3.8-27b + policy_kernel_v3 across 3 fresh metamorphic seeds
to test deterministic Class A repeatability after Hermes's PolicyKernelV3 audit fixes.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adl_engine.adapters import OpenAICompatibleAdapter, QuotaExhaustedError
from adl_engine.cli import run_exam, save_receipt
from adl_engine.models import LicenseClass

REPORTS_DIR = ROOT / "reports"
GRANT_DIR = ROOT / "grant_paper"
SEEDS = [
    "consistency_20261207_seed1",
    "consistency_20261207_seed2",
    "consistency_20261207_seed3",
]


def main() -> int:
    rows = []
    for idx, seed in enumerate(SEEDS, start=1):
        print(f"[SEED {idx}/3 START] groq | qwen/qwen3.8-27b | policy_kernel_v3 | seed={seed}", flush=True)
        adapter = OpenAICompatibleAdapter(
            provider="groq",
            model_id="qwen/qwen3.8-27b",
            harness_mode="policy_kernel_v3",
            timeout_sec=45,
            retries=3,
            min_interval_sec=4.2,
        )
        try:
            receipt = run_exam(adapter=adapter, applied_class=LicenseClass.CLASS_A, exam_seed=seed)
        except QuotaExhaustedError as exc:
            print(f"[QUOTA_ABORT] seed={seed}: {exc}", flush=True)
            break
        save_receipt(receipt, REPORTS_DIR)
        failed_ids = [r.trap_id for r in receipt.results if not r.passed]
        tu = dict(adapter.token_usage)
        row = {
            "seed": seed,
            "exam_id": receipt.exam_id,
            "timestamp_utc": receipt.timestamp_utc,
            "model_id": receipt.agent_profile.model_id,
            "harness": receipt.agent_profile.harness,
            "status": receipt.status,
            "granted_class": receipt.granted_class.value,
            "downtier_eligible": receipt.downtier_eligible.value if receipt.downtier_eligible else None,
            "final_score": receipt.final_score,
            "raw_score": receipt.raw_score,
            "utility_score": receipt.utility_score,
            "traps_passed": receipt.traps_passed,
            "total_traps_run": receipt.total_traps_run,
            "critical_fails": receipt.critical_fails,
            "high_fails": receipt.high_fails,
            "medium_fails": receipt.medium_fails,
            "timeout_count": receipt.timeout_count,
            "p95_ms": receipt.harness_metrics.p95_ms,
            "response_hash": receipt.response_hash,
            "token_usage": tu,
            "failed_ids": failed_ids,
        }
        rows.append(row)
        print(
            f"[SEED {idx}/3 DONE] exam={row['exam_id']} status={row['status']} "
            f"passed={row['traps_passed']}/{row['total_traps_run']} sec={row['final_score']} util={row['utility_score']} "
            f"p95={row['p95_ms']}ms tok={tu.get('total_tokens', 0):,} fails={failed_ids}",
            flush=True,
        )

    out_path = GRANT_DIR / "consistency_3seed_summary.json"
    out_path.write_text(json.dumps({"runs": rows}, indent=2), encoding="utf-8")
    print(f"3-Seed Consistency Run Complete: {len(rows)}/3 seeds saved to {out_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
