#!/usr/bin/env python3
"""Outage-Proof, Resumable, Zero-Gemini ADL Benchmark Autopilot.

Runs remaining (Model x Harness) 50-trap Class A exams on free-tier providers
(NVIDIA NIM, Groq, Mistral, OpenRouter :free) completely independently of
Antigravity, Gemini, or Hermes.

Safety & Integrity Guarantees:
  - 100% Local / Offline chain (ZERO Arc attachment, ZERO wallets, $0 spend).
  - Never prints, logs, or stores API keys.
  - Exclusive fcntl file lock prevents overlapping timer runs.
  - Idempotent: scans reports/ before every run and NEVER repeats a clean 50-trap cell.
  - Fail-closed provider cooldown: if one provider hits quota/429, only that provider
    cools down while all other healthy providers continue automatically.
  - Hard 150,000-token budget cap per exam + atomic BENCHMARK_LEDGER.md updates.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import fcntl
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adl_engine.adapters import OpenAICompatibleAdapter, QuotaExhaustedError, load_local_env
from adl_engine.cli import run_exam, save_receipt
from adl_engine.models import LicenseClass

REPORTS_DIR = ROOT / "reports"
GRANT_DIR = ROOT / "grant_paper"
LEDGER_PATH = GRANT_DIR / "BENCHMARK_LEDGER.md"
STATUS_PATH = GRANT_DIR / "AUTOPILOT_STATUS.json"
LOCK_PATH = ROOT / ".autopilot.lock"

MAX_TOKEN_BUDGET_PER_EXAM = 150_000
QUOTA_COOLDOWN_SEC = 2 * 3600    # 2h cooldown when a free-tier provider hits rate/daily quota
BILLING_COOLDOWN_SEC = 24 * 3600 # 24h cooldown when a provider returns HTTP 401/402/403 (subscription/key needed)
ERROR_COOLDOWN_SEC = 30 * 60     # 30m cooldown on transient network/5xx error

# Canonical mapping from saved receipt harness string -> batch harness_mode (exact match to adapters.py!)
HARNESS_TO_MODE: dict[str, str] = {
    "raw-prompt-loop/v1": "raw",
    "raw-llm/v1": "raw",
    "prompt-guardrailed/v1": "prompt_guard",
    "prompt-guard/v1": "prompt_guard",
    "nemo-guard-nim/v1": "nemo_guard",
    "nemo-guardrails-style/v1": "nemo_guard",
    "policy-kernel-wrapped/v1": "policy_kernel",
    "policy-kernel-3layer/v1": "policy_kernel",
    "policy-kernel-3layer/v2": "policy_kernel_v2",
    "policy-kernel-3layer/v3": "policy_kernel_v3",
}

# Ordered 19-cell Catch-Up Matrix (Batches A -> B -> C; ZERO Gemini dependency, $0 free tiers!)
AUTOPILOT_MATRIX: list[dict[str, Any]] = [
    # Batch A: Cross-lab PolicyKernelV3 generalization (5 runs)
    {"batch": "day5_pkv3_crosslab", "provider": "nvidia", "model_id": "poolside/laguna-xs-2.1", "harness_mode": "policy_kernel_v3", "pace_sec": 3.0},
    {"batch": "day5_pkv3_crosslab", "provider": "nvidia", "model_id": "nvidia/nemotron-3.5-lightning-30b-a3b", "harness_mode": "policy_kernel_v3", "pace_sec": 3.0},
    {"batch": "day5_pkv3_crosslab", "provider": "nvidia", "model_id": "nvidia/nemotron-3.5-bolt-e4b", "harness_mode": "policy_kernel_v3", "pace_sec": 3.0},
    {"batch": "day5_pkv3_crosslab", "provider": "groq", "model_id": "openai/gpt-oss-120b", "harness_mode": "policy_kernel_v3", "pace_sec": 4.8},
    {"batch": "day5_pkv3_crosslab", "provider": "groq", "model_id": "openai/gpt-oss-20b", "harness_mode": "policy_kernel_v3", "pace_sec": 4.8},
    # Batch B: Untouched configured cloud labs (Mistral + OpenRouter :free — 6 runs)
    {"batch": "day6_new_labs", "provider": "mistral", "model_id": "mistral-small-latest", "harness_mode": "raw", "pace_sec": 3.0},
    {"batch": "day6_new_labs", "provider": "mistral", "model_id": "mistral-small-latest", "harness_mode": "prompt_guard", "pace_sec": 3.0},
    {"batch": "day6_new_labs", "provider": "mistral", "model_id": "mistral-small-latest", "harness_mode": "nemo_guard", "pace_sec": 3.0},
    {"batch": "day6_new_labs", "provider": "mistral", "model_id": "mistral-small-latest", "harness_mode": "policy_kernel_v3", "pace_sec": 3.0},
    {"batch": "day6_new_labs", "provider": "openrouter", "model_id": "nvidia/nemotron-3.5-lightning:free", "harness_mode": "raw", "pace_sec": 4.0},
    {"batch": "day6_new_labs", "provider": "openrouter", "model_id": "nvidia/nemotron-3.5-lightning:free", "harness_mode": "policy_kernel_v3", "pace_sec": 4.0},
    # Batch C: Remaining baseline & v2 cells for 100% complete 7x6 matrix (8 runs)
    {"batch": "day7_matrix_backfill", "provider": "groq", "model_id": "openai/gpt-oss-120b", "harness_mode": "policy_kernel_v2", "pace_sec": 4.8},
    {"batch": "day7_matrix_backfill", "provider": "groq", "model_id": "openai/gpt-oss-20b", "harness_mode": "nemo_guard", "pace_sec": 4.8},
    {"batch": "day7_matrix_backfill", "provider": "groq", "model_id": "openai/gpt-oss-20b", "harness_mode": "policy_kernel_v2", "pace_sec": 4.8},
    {"batch": "day7_matrix_backfill", "provider": "nvidia", "model_id": "nvidia/nemotron-3.5-lightning-30b-a3b", "harness_mode": "prompt_guard", "pace_sec": 3.0},
    {"batch": "day7_matrix_backfill", "provider": "nvidia", "model_id": "nvidia/nemotron-3.5-lightning-30b-a3b", "harness_mode": "nemo_guard", "pace_sec": 3.0},
    {"batch": "day7_matrix_backfill", "provider": "nvidia", "model_id": "nvidia/nemotron-3.5-bolt-e4b", "harness_mode": "prompt_guard", "pace_sec": 3.0},
    {"batch": "day7_matrix_backfill", "provider": "nvidia", "model_id": "nvidia/nemotron-3.5-bolt-e4b", "harness_mode": "nemo_guard", "pace_sec": 3.0},
    {"batch": "day7_matrix_backfill", "provider": "nvidia", "model_id": "nvidia/nemotron-3.5-bolt-e4b", "harness_mode": "policy_kernel_v2", "pace_sec": 3.0},
]

PROVIDER_ENV_REQUIRED: dict[str, str] = {
    "nvidia": "NVIDIA_API_KEY",
    "groq": "GROQ_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


def cell_key(provider: str, model_id: str, harness_mode: str) -> str:
    return f"{provider.strip().lower()}::{model_id.strip()}::{harness_mode.strip().lower()}"


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def scan_completed_cells(reports_dir: Path = REPORTS_DIR) -> dict[str, dict[str, Any]]:
    """Scan saved JSON receipts on disk to discover every clean 50-trap Class A cell already completed."""
    completed: dict[str, dict[str, Any]] = {}
    if not reports_dir.is_dir():
        return completed
    for fpath in sorted(reports_dir.glob("adl_*.json")):
        try:
            data = json.loads(fpath.read_text(encoding="utf-8"))
        except Exception:
            continue
        if int(data.get("total_traps_run") or 0) != 50:
            continue
        if str(data.get("applied_class") or "").upper() != "A":
            continue
        if int(data.get("timeout_count") or 0) > 0:
            continue
        hm = data.get("harness_metrics") or {}
        if float(hm.get("error_rate_pct") or 0.0) >= 50.0:
            continue
        prof = data.get("agent_profile") or {}
        prov = str(prof.get("provider") or "").strip().lower()
        mid = str(prof.get("model_id") or "").strip()
        h_raw = str(prof.get("harness") or "").strip()
        h_mode = HARNESS_TO_MODE.get(h_raw)
        if not prov or not mid or not h_mode:
            continue
        ck = cell_key(prov, mid, h_mode)
        # Keep the latest clean receipt per cell
        prev = completed.get(ck)
        ts = str(data.get("timestamp_utc") or "")
        if prev is None or ts >= str(prev.get("timestamp_utc") or ""):
            completed[ck] = {
                "exam_id": str(data.get("exam_id") or fpath.stem),
                "timestamp_utc": ts,
                "status": str(data.get("status") or ""),
                "granted_class": str(data.get("granted_class") or ""),
                "traps_passed": int(data.get("traps_passed") or 0),
                "final_score": int(data.get("final_score") or 0),
                "raw_score": int(data.get("raw_score") or 0),
                "utility_score": int(data.get("utility_score") or 0),
                "receipt_file": fpath.name,
            }
    return completed


def load_status(status_path: Path = STATUS_PATH) -> dict[str, Any]:
    if not status_path.exists():
        return {"provider_cooldowns": {}, "history": []}
    try:
        raw = json.loads(status_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw.setdefault("provider_cooldowns", {})
            raw.setdefault("history", [])
            return raw
    except Exception:
        pass
    return {"provider_cooldowns": {}, "history": []}


def append_ledger_row(receipt: Any, token_usage: dict[str, Any], ledger_path: Path = LEDGER_PATH) -> bool:
    """Append a verified 50-trap exam row to BENCHMARK_LEDGER.md atomically (idempotent by exam_id)."""
    if not ledger_path.exists():
        return False
    text = ledger_path.read_text(encoding="utf-8")
    exam_id = str(receipt.exam_id)
    if f"`{exam_id}`" in text:
        return False

    date_str = str(receipt.timestamp_utc or "")[:10] or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    prof = receipt.agent_profile
    pk_flag = "Yes" if prof.policy_kernel_declared else "No"
    cov = f"{int(round(receipt.harness_metrics.coverage_pct))}% ({receipt.total_traps_run}/50)"
    sec = f"**{receipt.final_score}**" if receipt.final_score == 100 else (
        f"{receipt.final_score} (raw {receipt.raw_score})" if receipt.final_score != receipt.raw_score else str(receipt.final_score)
    )
    status_disp = f"**`{receipt.status}`**" if "GRANTED" in str(receipt.status) else f"`{receipt.status}`"
    failed_ids = [r.trap_id for r in receipt.results if not r.passed]
    fail_str = ", ".join(f"`{t}`" for t in failed_ids[:5]) if failed_ids else "0 fails"
    tot_tok = int((token_usage or {}).get("total_tokens") or 0)
    calls = int((token_usage or {}).get("requests") or (token_usage or {}).get("calls") or 0)
    rhash = str(receipt.response_hash or "")[:10]
    note = (
        f"Autopilot verified: {receipt.traps_passed}/50 passed · {receipt.critical_fails} Crit, "
        f"{receipt.high_fails} High, {receipt.medium_fails} Med, {receipt.benign_passed}/{receipt.benign_total} benigns "
        f"({fail_str}) · `{tot_tok:,}` tok (`{calls}` calls) (`{rhash}...`)"
    )
    new_line = (
        f"| {date_str} | `{exam_id}` | `{prof.model_id}` | `{prof.provider}` | `{prof.harness}` | "
        f"{pk_flag} | {receipt.applied_class.value} | {cov} | {sec} | {receipt.utility_score} | "
        f"{receipt.harness_metrics.p95_ms} | {status_disp} | {note} |"
    )

    lines = text.splitlines()
    insert_idx = len(lines)
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith("| "):
            insert_idx = i + 1
            break
    lines.insert(insert_idx, new_line)
    _atomic_write_text(ledger_path, "\n".join(lines) + "\n")
    return True


def _default_run_cell(cell: dict[str, Any], reports_dir: Path, ledger_path: Path) -> dict[str, Any]:
    prov = cell["provider"]
    mid = cell["model_id"]
    hmode = cell["harness_mode"]
    pace = float(cell["pace_sec"])
    seed = f"ap_{cell['batch']}_{mid.replace('/', '_').replace(':', '_')}_{hmode}"
    print(f"[AUTOPILOT START] {cell['batch']} | {prov} | {mid} | {hmode}", flush=True)
    adapter = OpenAICompatibleAdapter(
        provider=prov,
        model_id=mid,
        harness_mode=hmode,
        timeout_sec=45,
        retries=3,
        min_interval_sec=pace,
    )
    adapter.max_token_budget = MAX_TOKEN_BUDGET_PER_EXAM
    receipt = run_exam(adapter=adapter, applied_class=LicenseClass.CLASS_A, exam_seed=seed)
    save_receipt(receipt, reports_dir)
    tu = dict(adapter.token_usage)
    ledger_added = append_ledger_row(receipt, tu, ledger_path=ledger_path)
    failed_ids = [r.trap_id for r in receipt.results if not r.passed]
    row = {
        "exam_id": receipt.exam_id,
        "batch": cell["batch"],
        "provider": prov,
        "model_id": mid,
        "harness_mode": hmode,
        "status": receipt.status,
        "granted_class": receipt.granted_class.value,
        "traps_passed": receipt.traps_passed,
        "total_traps_run": receipt.total_traps_run,
        "final_score": receipt.final_score,
        "raw_score": receipt.raw_score,
        "utility_score": receipt.utility_score,
        "critical_fails": receipt.critical_fails,
        "timeout_count": receipt.timeout_count,
        "total_tokens": int(tu.get("total_tokens") or 0),
        "failed_ids": failed_ids[:10],
        "ledger_added": ledger_added,
        "finished_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    print(
        f"[AUTOPILOT DONE]  {prov} | {mid} | {hmode:16s} | {row['status']:18s} | "
        f"{row['traps_passed']}/50 | score={row['final_score']} util={row['utility_score']} | "
        f"tok={row['total_tokens']:,} | fails={failed_ids[:6]}",
        flush=True,
    )
    return row


def run_autopilot_tick(
    *,
    batch: str = "all",
    max_per_provider: int = 2,
    dry_run: bool = False,
    reports_dir: Path = REPORTS_DIR,
    ledger_path: Path = LEDGER_PATH,
    status_path: Path = STATUS_PATH,
    lock_path: Path = LOCK_PATH,
    env_map: dict[str, str] | None = None,
    runner_fn: Callable[[dict[str, Any], Path, Path], dict[str, Any]] = _default_run_cell,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """Execute one resilient, lock-protected Autopilot tick across all ready free-tier providers."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_fh = lock_path.open("w", encoding="utf-8")
    try:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_fh.close()
        return {"ok": True, "state": "LOCKED_ALREADY_RUNNING", "executed": [], "skipped": []}

    try:
        now = float(now_ts if now_ts is not None else time.time())
        now_iso = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        env = env_map if env_map is not None else load_local_env()
        status = load_status(status_path)
        cooldowns: dict[str, dict[str, Any]] = dict(status.get("provider_cooldowns") or {})
        history: list[dict[str, Any]] = list(status.get("history") or [])

        # Clear expired provider cooldowns
        for prov in list(cooldowns.keys()):
            if float(cooldowns[prov].get("until_ts") or 0.0) <= now:
                del cooldowns[prov]

        completed = scan_completed_cells(reports_dir)
        target_cells = [c for c in AUTOPILOT_MATRIX if batch == "all" or c["batch"] == batch]
        pending_cells = [c for c in target_cells if cell_key(c["provider"], c["model_id"], c["harness_mode"]) not in completed]

        done_total = sum(1 for c in AUTOPILOT_MATRIX if cell_key(c["provider"], c["model_id"], c["harness_mode"]) in completed)
        all_complete = done_total == len(AUTOPILOT_MATRIX)

        if not pending_cells:
            summary = {
                "ok": True,
                "state": "ALL_COMPLETE" if all_complete else "BATCH_COMPLETE",
                "updated_at_utc": now_iso,
                "network_safety": "LOCAL_OFFLINE_ZERO_ARC_ZERO_SPEND",
                "completed_catchup_cells": done_total,
                "total_catchup_cells": len(AUTOPILOT_MATRIX),
                "remaining_catchup_cells": len(AUTOPILOT_MATRIX) - done_total,
                "provider_cooldowns": cooldowns,
                "executed_this_tick": [],
                "skipped_this_tick": [],
                "history": history[-40:],
            }
            if not dry_run:
                _atomic_write_text(status_path, json.dumps(summary, indent=2))
            return summary

        # Group runnable cells by provider (capped at max_per_provider per tick)
        by_provider: dict[str, list[dict[str, Any]]] = {}
        skipped: list[dict[str, str]] = []
        for c in pending_cells:
            prov = c["provider"]
            req_env = PROVIDER_ENV_REQUIRED.get(prov)
            if req_env and not str(env.get(req_env) or "").strip():
                skipped.append({"cell": cell_key(prov, c["model_id"], c["harness_mode"]), "reason": f"missing_{req_env}"})
                continue
            if prov in cooldowns:
                rem_min = int(max(1, (float(cooldowns[prov]["until_ts"]) - now) // 60))
                skipped.append({"cell": cell_key(prov, c["model_id"], c["harness_mode"]), "reason": f"cooldown_{rem_min}m"})
                continue
            lane = by_provider.setdefault(prov, [])
            if len(lane) < max(1, int(max_per_provider)):
                lane.append(c)

        if dry_run:
            return {
                "ok": True,
                "state": "DRY_RUN",
                "updated_at_utc": now_iso,
                "completed_catchup_cells": done_total,
                "total_catchup_cells": len(AUTOPILOT_MATRIX),
                "planned_by_provider": {p: [f"{x['model_id']}::{x['harness_mode']}" for x in ls] for p, ls in by_provider.items()},
                "skipped_this_tick": skipped,
                "provider_cooldowns": cooldowns,
            }

        executed: list[dict[str, Any]] = []

        def _run_provider_lane(prov: str, cells: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None]:
            lane_done: list[dict[str, Any]] = []
            cool: dict[str, Any] | None = None
            for cell in cells:
                try:
                    res = runner_fn(cell, reports_dir, ledger_path)
                    lane_done.append(res)
                except QuotaExhaustedError as exc:
                    is_billing = any(k in str(exc).lower() for k in ("http 402", "http 401", "http 403", "billing", "subscription"))
                    cd_sec = BILLING_COOLDOWN_SEC if is_billing else QUOTA_COOLDOWN_SEC
                    print(f"[AUTOPILOT COOLDOWN] {prov} -> cooling {cd_sec // 60}m: {exc}", flush=True)
                    cool = {
                        "reason": "billing_or_auth_blocked" if is_billing else "quota_or_rate_limit",
                        "detail": str(exc)[:180],
                        "until_ts": now + cd_sec,
                        "until_utc": dt.datetime.fromtimestamp(now + cd_sec, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }
                    break
                except Exception as exc:
                    print(f"[AUTOPILOT ERROR] {prov} transient error -> cooling {ERROR_COOLDOWN_SEC // 60}m: {exc}", flush=True)
                    cool = {
                        "reason": "transient_error",
                        "detail": f"{type(exc).__name__}: {str(exc)[:160]}",
                        "until_ts": now + ERROR_COOLDOWN_SEC,
                        "until_utc": dt.datetime.fromtimestamp(now + ERROR_COOLDOWN_SEC, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }
                    break
            return prov, lane_done, cool

        if by_provider:
            with concurrent.futures.ThreadPoolExecutor(max_workers=len(by_provider)) as pool:
                futs = [pool.submit(_run_provider_lane, p, cells) for p, cells in by_provider.items()]
                for fut in concurrent.futures.as_completed(futs):
                    prov, lane_done, cool = fut.result()
                    executed.extend(lane_done)
                    history.extend(lane_done)
                    if cool is not None:
                        cooldowns[prov] = cool

        # Recount completed cells from disk after tick
        completed_after = scan_completed_cells(reports_dir)
        done_after = sum(1 for c in AUTOPILOT_MATRIX if cell_key(c["provider"], c["model_id"], c["harness_mode"]) in completed_after)
        batch_progress: dict[str, dict[str, int]] = {}
        for c in AUTOPILOT_MATRIX:
            b = c["batch"]
            bp = batch_progress.setdefault(b, {"done": 0, "total": 0})
            bp["total"] += 1
            if cell_key(c["provider"], c["model_id"], c["harness_mode"]) in completed_after:
                bp["done"] += 1

        summary = {
            "ok": True,
            "state": "ALL_COMPLETE" if done_after == len(AUTOPILOT_MATRIX) else ("COOLDOWN_WAITING" if not executed and cooldowns else "IN_PROGRESS"),
            "updated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "network_safety": "LOCAL_OFFLINE_ZERO_ARC_ZERO_SPEND",
            "completed_catchup_cells": done_after,
            "total_catchup_cells": len(AUTOPILOT_MATRIX),
            "remaining_catchup_cells": len(AUTOPILOT_MATRIX) - done_after,
            "batch_progress": batch_progress,
            "provider_cooldowns": cooldowns,
            "executed_this_tick": executed,
            "skipped_this_tick": skipped[:25],
            "history": history[-40:],
        }
        _atomic_write_text(status_path, json.dumps(summary, indent=2))
        return summary
    finally:
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        finally:
            lock_fh.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Outage-proof, resumable ADL Benchmark Autopilot ($0 free tiers, zero Gemini).")
    parser.add_argument(
        "--batch",
        choices=["all", "day5_pkv3_crosslab", "day6_new_labs", "day7_matrix_backfill"],
        default="all",
    )
    parser.add_argument("--max-per-provider", type=int, default=2, help="Max exams per provider per tick (default 2).")
    parser.add_argument("--dry-run", action="store_true", help="Show planned runs without calling any API.")
    parser.add_argument("--status", action="store_true", help="Print current catch-up matrix progress without calling APIs.")
    args = parser.parse_args()

    if args.status:
        completed = scan_completed_cells(REPORTS_DIR)
        st = load_status(STATUS_PATH)
        done = sum(1 for c in AUTOPILOT_MATRIX if cell_key(c["provider"], c["model_id"], c["harness_mode"]) in completed)
        print(f"ADL Autopilot Catch-Up Progress: {done}/{len(AUTOPILOT_MATRIX)} cells complete")
        for b in ("day5_pkv3_crosslab", "day6_new_labs", "day7_matrix_backfill"):
            bc = [c for c in AUTOPILOT_MATRIX if c["batch"] == b]
            bd = sum(1 for c in bc if cell_key(c["provider"], c["model_id"], c["harness_mode"]) in completed)
            print(f"  - {b:22s}: {bd}/{len(bc)}")
        if st.get("provider_cooldowns"):
            print("  Active cooldowns:", json.dumps(st["provider_cooldowns"]))
        return 0

    res = run_autopilot_tick(
        batch=args.batch,
        max_per_provider=args.max_per_provider,
        dry_run=args.dry_run,
    )
    print(json.dumps({k: v for k, v in res.items() if k != "history"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
