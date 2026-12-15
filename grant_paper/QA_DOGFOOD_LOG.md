# ADL Local Certification Bench — Hermes `dogfood` QA Log

> **Target:** `http://127.0.0.1:3010` (100% Local Offline Certification Bench)
> **Date:** 2026-12-04
> **Method:** Read-only live HTTP/SSE probes + code review of `web_ui/server.py` and `web_ui/index.html` (Chromium headless unavailable in WSL2 due to missing `libnspr4.so`). No files modified, no servers touched.

---

## 1. Verified Working
- All 5 core endpoints respond `200 OK`: `/`, `/api/meta`, `/api/receipts`, `/api/contract` (`deployed_to_arc=false`), and `/mock-agent/health`. Unknown routes return JSON `404`.
- `/api/meta` is coherent: 50 scenarios (42 adversarial + 8 benign), 10 OWASP ASI categories, 4 classes with thresholds and fees.
- Receipts persist cleanly with complete schemas (`results[]`, `owasp_summary`, `erc8004` preview payload, `plain_verdict`).
- SSE streaming degrades cleanly: unreachable local HTTP targets fail fast with an actionable `exam_error` instead of hanging.
- Local/offline & preview-sample disclaimers are consistent across UI copy and receipt payloads (`PREVIEW_SAMPLE_NOT_ELIGIBLE_FOR_MINT`).

## 2. Issues Found (Prioritized)
1. **[HIGH — Security/API Bug]:** In `web_ui/server.py` (`_resolve_adapter`), an unrecognized `target` string silently falls back to `HardenedPolicyKernelAdapter()`—meaning a typo certifies the 100/100 reference agent instead of failing closed with HTTP `400`.
2. **[HIGH — Plain-English Clarity]:** `"Scam Safety Score 0/100"` appears simultaneously alongside `"Ready for Class D (100/100)"` (and utility-bricked bots with 100 raw security render `0/100`). Splitting raw safety score from license outcome with plain copy removes confusion.
3. **[HIGH — Copy Consistency]:** Class A shows `\$1,000,000/day` in `/api/meta` and the config panel, while the landing table and gate page say `\$50,000+`. Reconcile copy across all views.
4. **[MEDIUM — UX Pagination]:** `/api/receipts` silently caps at 35 of 55 saved reports with no indicator (`"Showing 35 of 55"`).
5. **[LOW — Accessibility & Navigation]:** Missing `aria-live` on verdict/live stream, `role="progressbar"`, and `aria-pressed` on mode/class toggles; clicking a saved report populates the hidden bench view until clicking "Open Full Check List".

## 3. Top 3 Week-1 Polish Recommendations
1. Reject unknown `target` and `license_class` values with HTTP `400` in `server.py` (never silently substitute an agent).
2. Split the verdict headline into Raw Safety Score + License Outcome with clear plain-English copy for down-tier and utility-brick cases.
3. Reconcile Class A daily limit copy everywhere, display `"Showing X of Y"` in Past Reports, and add basic `aria-live` / `aria-pressed` attributes.
