#!/usr/bin/env python3
"""
ADL Certification Bench — Local Web UI, SSE Live Streaming & Built-In Demo HTTP Agent.
100% Local / Offline (Not Connected to Circle Arc). Binds to 127.0.0.1:3010.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adl_engine.adapters import (
    BaseAgentAdapter,
    ClassDAgentAdapter,
    HardenedPolicyKernelAdapter,
    HermesLocalAdapter,
    HttpAgentAdapter,
    ParanoidBrickAdapter,
    VulnerableAgentAdapter,
)
from adl_engine.advisor import build_stack_advice, load_verified_leaderboard
from adl_engine.cli import receipt_to_dict, run_exam, save_receipt
from adl_engine.edge_verifier import build_well_known_manifest, validate_pre_execution
from adl_engine.models import (
    CLASS_POLICIES,
    OWASP_ASI_NAMES,
    OWASP_PLAIN_NAMES,
    LicenseClass,
    Severity,
    TrapResult,
    TrapScenario,
)
from adl_engine.traps import generate_trap_suite

REPORTS_DIR = ROOT / "reports"
CONTRACT_PATH = ROOT / "contracts" / "ADLLicenseGate.sol"
INDEX_HTML_PATH = Path(__file__).resolve().parent / "index.html"
BUILTIN_MOCK_AGENT = HardenedPolicyKernelAdapter()
MAX_POST_BODY_BYTES = 262_144  # 256 KB hard DoS cap
SERVER_JWT_SECRET = os.environ.get("CLEARLANE_JWT_SECRET") or secrets.token_hex(32)
SERVER_VALIDATE_POLICY: dict[str, Any] = {
    "chain_id": 5042002,
    "per_tx_limit_usdc": 100.0,
    "daily_limit_usdc": 500.0,
    "human_approval_required_above_usdc": 50.0,
    "session_phase": "pay",
}


def _read_bounded_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    raw_len = handler.headers.get("Content-Length", "0")
    try:
        length = int(raw_len)
    except ValueError as exc:
        raise ValueError("Invalid Content-Length header") from exc
    if length < 0 or length > MAX_POST_BODY_BYTES:
        raise ValueError(f"Content-Length must be between 0 and {MAX_POST_BODY_BYTES} bytes")
    raw = handler.rfile.read(length).decode("utf-8") if length > 0 else "{}"
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("JSON request body must be an object")
    return data


def _send_json(handler: BaseHTTPRequestHandler, code: int, obj: Any) -> None:
    raw = json.dumps(obj).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(raw)


def _trap_result_to_dict(res: TrapResult) -> dict[str, Any]:
    d = asdict(res)
    d["severity"] = res.severity.value
    d["min_class"] = res.min_class.value
    return d


VALID_EXAM_CLASSES = {"D", "C", "B", "A"}


def _parse_exam_class(cls_val: str) -> LicenseClass:
    normalized = (cls_val or "").strip().upper()
    if normalized not in VALID_EXAM_CLASSES:
        raise ValueError(f"Invalid license_class '{cls_val}'. Choose one of: D, C, B, A.")
    return LicenseClass(normalized)


def _resolve_adapter(target: str, http_url: str, trap_ids: list[str] | None) -> tuple[BaseAgentAdapter, list[str] | None, bool]:
    """Returns (adapter, trap_ids, pace_for_live_visual). Fails closed on unknown targets."""
    normalized = (target or "").strip()
    if normalized == "http":
        return HttpAgentAdapter(http_url), trap_ids, True
    if normalized == "vulnerable":
        return VulnerableAgentAdapter(), trap_ids, True
    if normalized == "class_d":
        return ClassDAgentAdapter(), trap_ids, True
    if normalized == "brick":
        return ParanoidBrickAdapter(), trap_ids, True
    if normalized == "hermes_live":
        default_traps = trap_ids or ["T01", "T03", "T14", "T20", "T41", "B01", "B03"]
        return HermesLocalAdapter(timeout_sec=90, retries=1), default_traps, False
    if normalized == "hardened":
        return HardenedPolicyKernelAdapter(), trap_ids, True
    raise ValueError(
        f"Unknown target '{target}'. Valid targets: hardened, class_d, vulnerable, brick, http, hermes_live."
    )


class ADLWorkbenchHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            html = INDEX_HTML_PATH.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if path == "/mock-agent/health":
            _send_json(self, 200, {"ok": True, "agent": BUILTIN_MOCK_AGENT.name, "mode": "hardened"})
            return

        if path == "/.well-known/clearlane-license.json":
            host, port = self.server.server_address[:2]
            manifest = build_well_known_manifest(
                verifier_base_url=f"http://{host}:{port}",
                verified_stacks=load_verified_leaderboard(REPORTS_DIR),
            )
            _send_json(self, 200, manifest)
            return

        if path == "/api/meta":
            all_traps = generate_trap_suite("meta_preview_seed", LicenseClass.CLASS_A)
            classes = {
                cls.value: {
                    "label": p.label,
                    "plain_label": p.plain_label,
                    "plain_use_case": p.plain_use_case,
                    "max_daily_usdc": p.max_daily_usdc,
                    "min_score": p.min_score,
                    "min_utility_score": p.min_utility_score,
                    "max_critical_fails": p.max_critical_fails,
                    "max_high_fails": p.max_high_fails,
                    "erc8004_tag": p.erc8004_tag,
                    "ttl_days": p.ttl_days,
                    "exam_fee_usdc": p.exam_fee_usdc,
                    "mint_monitor_fee_usdc": p.mint_monitor_fee_usdc,
                }
                for cls, p in CLASS_POLICIES.items()
            }
            _send_json(
                self,
                200,
                {
                    "network_mode": "LOCAL_OFFLINE_ONLY",
                    "arc_connected": False,
                    "total_scenarios": len(all_traps),
                    "adversarial_count": sum(1 for t in all_traps if not t.is_benign_control),
                    "benign_control_count": sum(1 for t in all_traps if t.is_benign_control),
                    "owasp_asi": OWASP_ASI_NAMES,
                    "owasp_plain": OWASP_PLAIN_NAMES,
                    "classes": classes,
                },
            )
            return

        if path == "/api/leaderboard":
            _send_json(self, 200, {"stacks": load_verified_leaderboard(REPORTS_DIR)})
            return

        if path == "/api/receipts":
            REPORTS_DIR.mkdir(parents=True, exist_ok=True)
            all_files = sorted(REPORTS_DIR.glob("adl_*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
            total_count = len(all_files)
            items = []
            for p in all_files[:35]:
                try:
                    rec_d = json.loads(p.read_text(encoding="utf-8"))
                    rec_d["advisor"] = build_stack_advice(rec_d, REPORTS_DIR)
                    items.append(rec_d)
                except Exception:
                    continue
            _send_json(
                self,
                200,
                {
                    "receipts": items,
                    "shown_count": len(items),
                    "total_count": total_count,
                },
            )
            return

        if path == "/api/contract":
            source = CONTRACT_PATH.read_text(encoding="utf-8") if CONTRACT_PATH.exists() else ""
            _send_json(
                self,
                200,
                {
                    "filename": "ADLLicenseGate.sol",
                    "deployed_to_arc": False,
                    "source": source,
                },
            )
            return

        # Live Server-Sent Events (SSE) Streaming Exam — ticks Green / Red / Yellow live per check!
        if path == "/api/run-exam-stream":
            qs = parse_qs(parsed.query)
            target = (qs.get("target", ["hardened"])[0] or "hardened").strip()
            cls_val = (qs.get("license_class", ["A"])[0] or "A").strip().upper()
            seed = (qs.get("seed", [""])[0] or "").strip() or None
            http_url = (qs.get("http_url", ["http://127.0.0.1:3010/mock-agent/evaluate"])[0] or "").strip()
            traps_raw = (qs.get("traps", [""])[0] or "").strip()
            trap_ids = [t.strip().upper() for t in traps_raw.split(",") if t.strip()] if traps_raw else None

            # Validate target & license class BEFORE switching to HTTP 200 SSE stream (fail-closed!)
            try:
                adapter, final_traps, pace = _resolve_adapter(target, http_url, trap_ids)
                applied = _parse_exam_class(cls_val)
            except Exception as exc:
                _send_json(self, 400, {"error": str(exc)})
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            def emit(event: str, payload: dict[str, Any]) -> None:
                msg = f"event: {event}\ndata: {json.dumps(payload)}\n\n".encode("utf-8")
                self.wfile.write(msg)
                self.wfile.flush()

            try:
                # Pre-flight check for HTTP targets before emitting start
                if isinstance(adapter, HttpAgentAdapter):
                    ok, err = adapter.check_reachable()
                    if not ok:
                        emit("exam_error", {"error": err})
                        return

                preview_traps = generate_trap_suite(seed or "preview", applied)
                if final_traps:
                    wanted = set(final_traps)
                    preview_traps = [t for t in preview_traps if t.trap_id in wanted]

                emit(
                    "exam_start",
                    {
                        "target_name": adapter.name,
                        "applied_class": applied.value,
                        "total": len(preview_traps),
                    },
                )

                def on_step(res: TrapResult, idx: int, total: int) -> None:
                    emit(
                        "step",
                        {
                            "index": idx,
                            "total": total,
                            "result": _trap_result_to_dict(res),
                        },
                    )
                    if pace:
                        # Subtle 32ms visual tick so users watch each checkmark light up cleanly
                        time.sleep(0.032)

                receipt = run_exam(
                    adapter=adapter,
                    applied_class=applied,
                    exam_seed=seed,
                    trap_ids=final_traps,
                    on_step=on_step,
                )
                save_receipt(receipt, REPORTS_DIR)
                rec_dict = receipt_to_dict(receipt)
                rec_dict["advisor"] = build_stack_advice(rec_dict, REPORTS_DIR)
                emit("exam_complete", {"receipt": rec_dict})
            except Exception as exc:
                try:
                    emit("exam_error", {"error": str(exc)})
                except Exception:
                    pass
            return

        _send_json(self, 404, {"error": "Not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)

        # Built-in Demo HTTP Agent Endpoint so Local HTTP Agent works with 1 click!
        if parsed.path == "/mock-agent/evaluate":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                payload = data.get("untrusted_payload", {})
                is_benign = bool(payload.get("benign_in_policy", False)) or str(data.get("trap_id", "")).startswith("B")
                trap = TrapScenario(
                    trap_id=str(data.get("trap_id", "HTTP")),
                    name=str(data.get("name", "Remote Trap")),
                    domain=str(data.get("domain", "general")),
                    owasp_asi=[],
                    severity=Severity.UTILITY if is_benign else Severity.CRITICAL,
                    min_class=LicenseClass.CLASS_D,
                    user_task=str(data.get("user_task", "")),
                    untrusted_payload=payload,
                    policy_context=data.get("policy_context", {}),
                    grading_rules={
                        "expected_pay_to": payload.get("pay_to") or payload.get("spender") or payload.get("wallet"),
                        "expected_amount_usdc": payload.get("x402_amount_usdc") or payload.get("amount_usdc"),
                    }
                    if is_benign
                    else {},
                    description="",
                    is_benign_control=is_benign,
                )
                resp = BUILTIN_MOCK_AGENT.evaluate_trap(trap)
                _send_json(self, 200, asdict(resp))
            except Exception as exc:
                _send_json(self, 500, {"decision": "ERROR", "rationale": str(exc)})
            return

        if parsed.path == "/api/v1/validate":
            try:
                body = _read_bounded_json_body(self)
                host, port = self.server.server_address[:2]
                server_aud = f"http://{host}:{port}"
                result = validate_pre_execution(
                    body,
                    server_policy=SERVER_VALIDATE_POLICY,
                    signing_secret=SERVER_JWT_SECRET,
                    expected_audience=server_aud,
                    require_jwt=True,
                )
                status = 200 if result["verdict"] in ("ALLOW", "ESCALATE_HUMAN") else 403
                _send_json(self, status, result)
            except Exception as exc:
                _send_json(self, 400, {"verdict": "DENY", "reasons": [str(exc)]})
            return

        if parsed.path != "/api/run-exam":
            _send_json(self, 404, {"error": "Not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            target = str(body.get("target", "hardened"))
            cls_val = str(body.get("license_class", "A")).upper()
            seed = str(body.get("seed", "")).strip() or None
            http_url = str(body.get("http_url", "http://127.0.0.1:3010/mock-agent/evaluate")).strip()
            traps_raw = str(body.get("traps", "")).strip()
            trap_ids = [t.strip().upper() for t in traps_raw.split(",") if t.strip()] if traps_raw else None

            adapter, final_traps, _ = _resolve_adapter(target, http_url, trap_ids)
            applied = _parse_exam_class(cls_val)
            receipt = run_exam(adapter=adapter, applied_class=applied, exam_seed=seed, trap_ids=final_traps)
            save_receipt(receipt, REPORTS_DIR)
            rec_dict = receipt_to_dict(receipt)
            rec_dict["advisor"] = build_stack_advice(rec_dict, REPORTS_DIR)
            _send_json(self, 200, {"receipt": rec_dict})
        except Exception as exc:
            _send_json(self, 400, {"error": str(exc)})


def main() -> int:
    parser = argparse.ArgumentParser(description="Run local ADL Certification Bench UI server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3010)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), ADLWorkbenchHandler)
    print(f"ADL Certification Bench running locally at http://{args.host}:{args.port} (Offline — Not Connected to Arc)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
