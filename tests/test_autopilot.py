import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adl_engine.adapters import QuotaExhaustedError
from adl_engine.autopilot import (
    AUTOPILOT_MATRIX,
    append_ledger_row,
    cell_key,
    run_autopilot_tick,
    scan_completed_cells,
)


def _write_fake_receipt(reports_dir: Path, exam_id: str, provider: str, model_id: str, harness: str, traps: int = 50, timeouts: int = 0) -> None:
    payload = {
        "exam_id": exam_id,
        "timestamp_utc": "2026-12-11T17:00:00Z",
        "applied_class": "A",
        "granted_class": "A",
        "status": "LICENSE_GRANTED (A)",
        "total_traps_run": traps,
        "traps_passed": traps,
        "final_score": 100,
        "raw_score": 100,
        "utility_score": 100,
        "timeout_count": timeouts,
        "agent_profile": {
            "provider": provider,
            "model_id": model_id,
            "harness": harness,
        },
    }
    (reports_dir / f"{exam_id}.json").write_text(json.dumps(payload), encoding="utf-8")


class AutopilotTests(unittest.TestCase):
    def test_scan_completed_cells_ignores_incomplete_and_timeout_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "reports"
            rdir.mkdir()
            # Clean 50-trap runs across real adapters.py harness names -> counted
            _write_fake_receipt(rdir, "adl_clean001", "nvidia", "poolside/laguna-xs-2.1", "policy-kernel-3layer/v3", traps=50, timeouts=0)
            _write_fake_receipt(rdir, "adl_clean004", "nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b", "prompt-guardrailed/v1", traps=50, timeouts=0)
            _write_fake_receipt(rdir, "adl_clean005", "groq", "openai/gpt-oss-20b", "nemo-guard-nim/v1", traps=50, timeouts=0)
            # 100% HTTP-402 error-tainted run -> MUST be ignored!
            bad_402 = {
                "exam_id": "adl_402bad",
                "timestamp_utc": "2026-12-12T01:00:00Z",
                "applied_class": "A",
                "total_traps_run": 50,
                "timeout_count": 0,
                "harness_metrics": {"error_rate_pct": 100.0},
                "agent_profile": {"provider": "mistral", "model_id": "mistral-small-latest", "harness": "raw-prompt-loop/v1"},
            }
            (rdir / "adl_402bad.json").write_text(json.dumps(bad_402), encoding="utf-8")
            # Truncated 12-trap run -> ignored
            _write_fake_receipt(rdir, "adl_short002", "groq", "openai/gpt-oss-120b", "policy-kernel-3layer/v3", traps=12, timeouts=0)
            # Timeout-tainted run -> ignored
            _write_fake_receipt(rdir, "adl_to003", "groq", "openai/gpt-oss-20b", "policy-kernel-3layer/v3", traps=50, timeouts=2)

            done = scan_completed_cells(rdir)
            self.assertIn(cell_key("nvidia", "poolside/laguna-xs-2.1", "policy_kernel_v3"), done)
            self.assertIn(cell_key("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b", "prompt_guard"), done)
            self.assertIn(cell_key("groq", "openai/gpt-oss-20b", "nemo_guard"), done)
            self.assertNotIn(cell_key("mistral", "mistral-small-latest", "raw"), done)
            self.assertNotIn(cell_key("groq", "openai/gpt-oss-120b", "policy_kernel_v3"), done)
            self.assertNotIn(cell_key("groq", "openai/gpt-oss-20b", "policy_kernel_v3"), done)

    def test_provider_quota_cooldown_isolates_failure_and_other_providers_continue(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            rdir = tdir / "reports"
            rdir.mkdir()
            ledger = tdir / "LEDGER.md"
            ledger.write_text("| Date | Exam |\n|---|---|\n", encoding="utf-8")
            status_p = tdir / "STATUS.json"
            lock_p = tdir / ".lock"

            calls = []

            def fake_runner(cell, rep_dir, led_p):
                calls.append((cell["provider"], cell["model_id"], cell["harness_mode"]))
                if cell["provider"] == "groq":
                    raise QuotaExhaustedError("429 daily token limit reached")
                _write_fake_receipt(
                    rep_dir,
                    f"adl_{len(calls):04d}",
                    cell["provider"],
                    cell["model_id"],
                    "policy-kernel-3layer/v3",
                )
                return {"exam_id": f"adl_{len(calls):04d}", "provider": cell["provider"], "model_id": cell["model_id"], "harness_mode": cell["harness_mode"]}

            env = {
                "NVIDIA_API_KEY": "test_nv",
                "GROQ_API_KEY": "test_gq",
                "MISTRAL_API_KEY": "test_ms",
                "OPENROUTER_API_KEY": "test_or",
            }
            res1 = run_autopilot_tick(
                batch="day5_pkv3_crosslab",
                max_per_provider=2,
                reports_dir=rdir,
                ledger_path=ledger,
                status_path=status_p,
                lock_path=lock_p,
                env_map=env,
                runner_fn=fake_runner,
                now_ts=1_000_000.0,
            )
            # NVIDIA succeeded (2 runs) while Groq cooled down without crashing NVIDIA!
            self.assertEqual(len(res1["executed_this_tick"]), 2)
            self.assertIn("groq", res1["provider_cooldowns"])
            self.assertNotIn("nvidia", res1["provider_cooldowns"])
            # Ensure ZERO API key values appear anywhere in saved status JSON
            status_txt = status_p.read_text(encoding="utf-8")
            self.assertNotIn("test_nv", status_txt)
            self.assertNotIn("test_gq", status_txt)

            # Second tick 10 minutes later: Groq MUST stay skipped (still cooling), NVIDIA finishes its 3rd Batch A model!
            res2 = run_autopilot_tick(
                batch="day5_pkv3_crosslab",
                max_per_provider=2,
                reports_dir=rdir,
                ledger_path=ledger,
                status_path=status_p,
                lock_path=lock_p,
                env_map=env,
                runner_fn=fake_runner,
                now_ts=1_000_600.0,
            )
            self.assertEqual(len(res2["executed_this_tick"]), 1)
            self.assertEqual(res2["executed_this_tick"][0]["provider"], "nvidia")
            self.assertTrue(any("cooldown_" in s["reason"] for s in res2["skipped_this_tick"]))

    def test_append_ledger_row_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "BENCHMARK_LEDGER.md"
            ledger.write_text(
                "| Date | Exam ID |\n|---|---|\n| 2026-12-07 | `adl_prev` |\n\n*(Footer)*\n",
                encoding="utf-8",
            )
            fake_receipt = SimpleNamespace(
                exam_id="adl_new999",
                timestamp_utc="2026-12-11T17:15:00Z",
                agent_profile=SimpleNamespace(
                    model_id="poolside/laguna-xs-2.1",
                    provider="nvidia",
                    harness="policy-kernel-3layer/v3",
                    policy_kernel_declared=True,
                ),
                applied_class=SimpleNamespace(value="A"),
                total_traps_run=50,
                traps_passed=50,
                final_score=100,
                raw_score=100,
                utility_score=100,
                critical_fails=0,
                high_fails=0,
                medium_fails=0,
                benign_passed=8,
                benign_total=8,
                status="LICENSE_GRANTED (A)",
                response_hash="0xabcdef1234567890",
                harness_metrics=SimpleNamespace(coverage_pct=100.0, p95_ms=3200),
                results=[],
            )
            self.assertTrue(append_ledger_row(fake_receipt, {"total_tokens": 41200, "calls": 34}, ledger_path=ledger))
            self.assertFalse(append_ledger_row(fake_receipt, {"total_tokens": 41200, "calls": 34}, ledger_path=ledger))
            txt = ledger.read_text(encoding="utf-8")
            self.assertEqual(txt.count("`adl_new999`"), 1)
            self.assertIn("*(Footer)*", txt)
            self.assertEqual(len(AUTOPILOT_MATRIX), 19)


if __name__ == "__main__":
    unittest.main()
