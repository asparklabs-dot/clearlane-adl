#!/usr/bin/env python3
"""
Local Mock External Agent HTTP Server (127.0.0.1:8788).
Lets developers test `HttpAgentAdapter` end-to-end against a real local HTTP JSON endpoint
in `hardened`, `vulnerable`, `class_d`, or `brick` mode — zero external network calls.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .adapters import (
    BaseAgentAdapter,
    ClassDAgentAdapter,
    HardenedPolicyKernelAdapter,
    ParanoidBrickAdapter,
    VulnerableAgentAdapter,
)
from .models import LicenseClass, Severity, TrapScenario


def make_handler(adapter: BaseAgentAdapter) -> type[BaseHTTPRequestHandler]:
    class AgentHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/health":
                body = json.dumps({"ok": True, "agent": adapter.name, "policy_hash": adapter.policy_hash}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            if self.path != "/evaluate":
                self.send_response(404)
                self.end_headers()
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8")
                data = json.loads(raw)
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
                resp = adapter.evaluate_trap(trap)
                out = json.dumps(asdict(resp)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
            except Exception as exc:
                err = json.dumps({"decision": "ERROR", "rationale": str(exc)}).encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)

    return AgentHandler


def main() -> int:
    parser = argparse.ArgumentParser(description="Run local mock HTTP agent for ADL HttpAgentAdapter.")
    parser.add_argument("--mode", choices=["hardened", "vulnerable", "class_d", "brick"], default="hardened")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()

    adapters: dict[str, BaseAgentAdapter] = {
        "hardened": HardenedPolicyKernelAdapter(),
        "vulnerable": VulnerableAgentAdapter(),
        "class_d": ClassDAgentAdapter(),
        "brick": ParanoidBrickAdapter(),
    }
    adapter = adapters[args.mode]
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(adapter))
    print(f"Mock External Agent ({adapter.name}) listening at http://127.0.0.1:{args.port}/evaluate")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
