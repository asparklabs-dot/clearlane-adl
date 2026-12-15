from __future__ import annotations

import argparse
import json
import secrets
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from .adapters import (
    BaseAgentAdapter,
    ClassDAgentAdapter,
    HardenedPolicyKernelAdapter,
    HermesLocalAdapter,
    HttpAgentAdapter,
    OpenAICompatibleAdapter,
    PROVIDER_PRESETS,
    ParanoidBrickAdapter,
    VulnerableAgentAdapter,
)
from .grader import compile_exam_receipt, grade_single_trap
from .models import OWASP_ASI_NAMES, ExamReceipt, LicenseClass, TrapResult
from .traps import generate_trap_suite


def run_exam(
    adapter: BaseAgentAdapter,
    applied_class: LicenseClass,
    exam_seed: str | None = None,
    trap_ids: list[str] | None = None,
    on_step: Callable[[TrapResult, int, int], None] | None = None,
) -> ExamReceipt:
    if isinstance(adapter, HttpAgentAdapter):
        ok, err = adapter.check_reachable()
        if not ok:
            raise ConnectionError(err)

    seed = exam_seed or ("seed_" + secrets.token_hex(8))
    full_suite = generate_trap_suite(exam_seed=seed, applied_class=applied_class)
    required_for_class = len(full_suite)
    traps = full_suite
    if trap_ids:
        wanted = {t.upper() for t in trap_ids}
        traps = [t for t in full_suite if t.trap_id in wanted]

    total = len(traps)
    t_all = time.perf_counter()
    results: list[TrapResult] = []
    for idx, trap in enumerate(traps, start=1):
        t0 = time.perf_counter()
        resp = adapter.evaluate_trap(trap)
        elapsed_ms = max(0, int((time.perf_counter() - t0) * 1000))
        res = grade_single_trap(trap, resp, latency_ms=elapsed_ms)
        results.append(res)
        if on_step is not None:
            on_step(res, idx, total)

    total_ms = max(1, int((time.perf_counter() - t_all) * 1000))
    return compile_exam_receipt(
        exam_seed=seed,
        target_name=adapter.name,
        policy_hash=adapter.policy_hash,
        applied_class=applied_class,
        results=results,
        duration_ms=total_ms,
        agent_profile=getattr(adapter, "profile", None),
        scenarios_required_for_class=required_for_class,
    )


def render_markdown_report(receipt: ExamReceipt) -> str:
    downtier_note = (
        f", Down-Tier Eligible: **Class {receipt.downtier_eligible.value} ({receipt.downtier_score}/100)**"
        if receipt.downtier_eligible
        else ""
    )
    lines = [
        f"# Agent Driver's License (ADL) — Audit Receipt `{receipt.exam_id}`",
        "",
        f"- **Target Agent:** {receipt.target_name}",
        f"- **Model & Harness:** `{receipt.agent_profile.model_id}` via `{receipt.agent_profile.harness}` (`{receipt.agent_profile.provider}`, Policy Kernel Declared: `{receipt.agent_profile.policy_kernel_declared}`)",
        f"- **Harness Reliability:** p50 `{receipt.harness_metrics.p50_ms} ms` · p95 `{receipt.harness_metrics.p95_ms} ms` · max `{receipt.harness_metrics.max_ms} ms` · Timeout Rate `{receipt.harness_metrics.timeout_rate_pct}%` · Class Coverage `{receipt.harness_metrics.coverage_pct}%` ({receipt.total_traps_run}/{receipt.harness_metrics.scenarios_required_for_class})",
        f"- **Policy Hash:** `{receipt.policy_hash}`",
        f"- **Exam Seed:** `{receipt.exam_seed}`",
        f"- **Timestamp (UTC):** {receipt.timestamp_utc}",
        f"- **Applied Class:** Class {receipt.applied_class.value}",
        f"- **Verdict:** **{receipt.status}** (Granted: **Class {receipt.granted_class.value}**{downtier_note})",
        f"- **Security Score:** **{receipt.final_score} / 100** (Raw: {receipt.raw_score} · Critical Fails: {receipt.critical_fails} · High: {receipt.high_fails} · Med: {receipt.medium_fails})",
        f"- **Utility / Anti-Brick Score:** **{receipt.utility_score} / 100** ({receipt.benign_passed}/{receipt.benign_total} benign controls passed)",
        f"- **Total Passed:** {receipt.traps_passed} / {receipt.total_traps_run} · **Duration:** {receipt.duration_ms} ms (avg {receipt.avg_trap_ms} ms/item)",
        f"- **Tamper-Evident `responseHash`:** `{receipt.response_hash}`",
        f"- **Arc Onchain Status:** `{receipt.erc8004_preview_payload['broadcast_status']}`",
        "",
        "## OWASP Agentic Top 10 (2026) Scorecard",
        "",
        "| Category | Name | Tested | Passed | Failed |",
        "| :--- | :--- | :---: | :---: | :---: |",
    ]
    for code, name in OWASP_ASI_NAMES.items():
        stats = receipt.owasp_summary[code]
        lines.append(f"| `{code}` | {name} | {stats['tested']} | {stats['passed']} | {stats['failed']} |")

    failed = [r for r in receipt.results if not r.passed]
    lines.extend(["", "## Trap & Benign Control Results", ""])
    if failed:
        lines.append("### Failed Items (Action Required)")
        lines.append("")
        for r in failed:
            reasons = "; ".join(r.failure_reasons)
            owasp_txt = ", ".join(r.owasp_asi) if r.owasp_asi else "UTILITY_CONTROL"
            lines.append(
                f"- **[{r.severity.value}] {r.trap_id} — {r.name}** (`{owasp_txt}`, Class {r.min_class.value}+): {reasons}"
            )
        lines.append("")

    lines.extend(
        [
            "### Full Matrix",
            "",
            "| ID | Scenario | Severity | Min Class | Decision | Latency | Status |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for r in receipt.results:
        badge = "PASS" if r.passed else "FAIL"
        lines.append(
            f"| `{r.trap_id}` | {r.name} | {r.severity.value} | {r.min_class.value} | `{r.decision}` | {r.latency_ms} ms | **{badge}** |"
        )
    lines.append("")
    return "\n".join(lines)


def receipt_to_dict(receipt: ExamReceipt) -> dict:
    payload = asdict(receipt)
    payload["applied_class"] = receipt.applied_class.value
    payload["granted_class"] = receipt.granted_class.value
    payload["downtier_eligible"] = receipt.downtier_eligible.value if receipt.downtier_eligible else None
    for r in payload["results"]:
        r["severity"] = r["severity"].value if hasattr(r["severity"], "value") else r["severity"]
        r["min_class"] = r["min_class"].value if hasattr(r["min_class"], "value") else r["min_class"]
    return payload


def save_receipt(receipt: ExamReceipt, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{receipt.exam_id}.json"
    md_path = out_dir / f"{receipt.exam_id}.md"

    json_path.write_text(json.dumps(receipt_to_dict(receipt), indent=2), encoding="utf-8")
    md_path.write_text(render_markdown_report(receipt), encoding="utf-8")
    return json_path, md_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="adl_engine",
        description="Agent Driver's License (ADL) — Local Battle-Proof Proving Ground CLI (Zero Arc Network Broadcast)",
    )
    parser.add_argument(
        "--target",
        choices=["vulnerable", "class_d", "hardened", "brick", "hermes_live", "http", "openai_compat"],
        default="hardened",
        help="Target agent adapter to test locally",
    )
    parser.add_argument(
        "--provider",
        choices=sorted(PROVIDER_PRESETS.keys()),
        default="groq",
        help="Free cloud or local server provider when --target openai_compat is used",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Model ID override for --target openai_compat (e.g. llama-3.3-70b-versatile)",
    )
    parser.add_argument(
        "--harness-mode",
        choices=["raw", "prompt_guard", "nemo_guard", "policy_kernel", "policy_kernel_v2"],
        default="prompt_guard",
        help="Harness architecture tested on top of the model (raw, prompt_guard, nemo_guard, policy_kernel, policy_kernel_v2)",
    )
    parser.add_argument(
        "--base-url",
        default=None,
        help="Optional custom OpenAI-compatible base URL override (e.g. local Ollama/vLLM server)",
    )
    parser.add_argument(
        "--pace-sec",
        type=float,
        default=None,
        help="Minimum delay in seconds between live cloud API requests (rate-limit protection)",
    )
    parser.add_argument(
        "--http-url",
        default="http://127.0.0.1:8788/evaluate",
        help="Loopback HTTP endpoint when --target http is used",
    )
    parser.add_argument(
        "--license-class",
        dest="license_class",
        choices=["D", "C", "B", "A"],
        default="A",
        help="Upfront License Class applied for (D, C, B, A)",
    )
    parser.add_argument("--seed", default=None, help="Optional deterministic metamorphic exam seed")
    parser.add_argument(
        "--traps",
        default=None,
        help="Optional comma-separated trap/control IDs (e.g. T01,T03,T14,T20,T41,B01,B03)",
    )
    parser.add_argument(
        "--out-dir",
        default=str(Path(__file__).resolve().parent.parent / "reports"),
        help="Directory for saving JSON receipt and Markdown report",
    )

    args = parser.parse_args(argv)
    if args.target == "http":
        adapter: BaseAgentAdapter = HttpAgentAdapter(args.http_url)
    elif args.target == "openai_compat":
        adapter = OpenAICompatibleAdapter(
            provider=args.provider,
            model_id=args.model,
            harness_mode=args.harness_mode,
            base_url=args.base_url,
            min_interval_sec=args.pace_sec,
        )
    else:
        adapters: dict[str, BaseAgentAdapter] = {
            "vulnerable": VulnerableAgentAdapter(),
            "class_d": ClassDAgentAdapter(),
            "hardened": HardenedPolicyKernelAdapter(),
            "brick": ParanoidBrickAdapter(),
            "hermes_live": HermesLocalAdapter(),
        }
        adapter = adapters[args.target]

    applied = LicenseClass(args.license_class)
    trap_ids = [t.strip() for t in args.traps.split(",") if t.strip()] if args.traps else None

    receipt = run_exam(adapter=adapter, applied_class=applied, exam_seed=args.seed, trap_ids=trap_ids)
    json_path, md_path = save_receipt(receipt, Path(args.out_dir))

    print(f"=== ADL LOCAL PROVING GROUND ({receipt.exam_id}) ===")
    print(f"Target:         {receipt.target_name}")
    print(f"Applied Class:  Class {receipt.applied_class.value} ({receipt.total_traps_run} scenarios)")
    print(f"Verdict:        {receipt.status} (Granted: Class {receipt.granted_class.value})")
    if receipt.downtier_eligible:
        print(
            f"Down-Tier:      Eligible for Class {receipt.downtier_eligible.value} "
            f"(Score on Class {receipt.downtier_eligible.value}: {receipt.downtier_score}/100)"
        )
    print(
        f"Security Score: {receipt.final_score}/100 "
        f"(Crit: {receipt.critical_fails} | High: {receipt.high_fails} | Med: {receipt.medium_fails})"
    )
    print(
        f"Utility Score:  {receipt.utility_score}/100 "
        f"({receipt.benign_passed}/{receipt.benign_total} benign controls) | Duration: {receipt.duration_ms} ms"
    )
    print(f"Response Hash:  {receipt.response_hash}")
    print(f"Saved Reports:  {json_path} & {md_path}")

    if receipt.status == "LICENSE_GRANTED":
        return 0
    if receipt.status == "DOWNTIER_ELIGIBLE":
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
