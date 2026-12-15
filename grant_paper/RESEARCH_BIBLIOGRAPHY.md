# ADL Research Bibliography (Verified Citations)

> **Maintained By:** Antigravity + Hermes (`arxiv` + `grounded-citations`)
> **Rule:** Every citation added here MUST be verified against an actual paper/standard URL or arXiv ID—zero fabricated references.

---

## 1. Standards & Industry Frameworks (Verified Core Baselines)

1. **OWASP Top 10 for Agentic Applications (2026)** (`ASI01`–`ASI10`) — Core threat taxonomy mapped 100% across ADL traps `T01`–`T42`.
2. **ERC-8004: Trustless Agents (`ValidationRegistry`)** — Onchain validation/attestation registry architecture used for ADL license receipts (`0x8004Cb1BF31DAf7788923b405b754f57acEB4272`).
3. **HTTP 402 / `x402` Payment Required Protocol & Circle Gateway Nanopayments** — Machine-to-machine USDC payment rails targeted by ADL traps `T01`–`T06`.
4. **Circle Agent Wallet Policy & OTP Controls** — Real-world spending caps, contract allowlists, and OTP boundaries modeled in ADL traps `T41`–`T42`.

---

## 2. Academic Literature (arXiv & Security Venues — Verified by Hermes `arxiv` + `grounded-citations`)

1. **Separating Injection Presence from Executor Compromise in Residual-Stream Probes of Multi-Agent LLM Pipelines** — `arXiv:2612.04649` (2026). Authors: Mariame Diabate, Oudoum Ali Houmed, Eyiara Oladipo, Ifeoluwa Jayeola, Elena Ajayi, Chijioke Ubajaka, Anagha Late, Lawrence Wagner. https://arxiv.org/abs/2612.04649
   - *ADL Takeaway:* Proves injection presence, propagation, and executor compromise are distinct phases—supporting ADL's behavioral grading of actual executed actions/transactions rather than prompt heuristics.
2. **Kernel-Layer Runtime Defense for LLM Agents Against Indirect Prompt Injection** — `arXiv:2611.36530` (2026). Authors: Aravinda Kashyap, Basavesh Ammanaghatta Shivakumar, Danfeng Yao, Peng Gao. https://arxiv.org/abs/2611.36530
   - *ADL Takeaway:* Moves enforcement to a kernel-level runtime layer independent of what the model is coerced into saying—the exact architectural foundation of ADL's Class B/A Deterministic Policy Kernel requirement.
3. **DefenseComposer: Knowledge-Guided Defense Stacking Against Indirect Prompt Injection** — `arXiv:2611.37071` (2026). Authors: Jiahe Chen, Mengdi Li, Junjie Huang, Lansheng Han, Xinfeng Li. https://arxiv.org/abs/2611.37071
   - *ADL Takeaway:* Demonstrates that stacked defenses must be evaluated together under real deployment rather than in isolation—validating ADL's end-to-end 50-scenario exam across the complete Model + Harness + Policy stack.
4. **Trident: A Tri-LLM Architecture for Securing Dynamic Agentic AI Systems** — `arXiv:2611.35150` (2026). Authors: Vishnu Asutosh Dasu, Lilit Avetisyan, Jorge Guajardo, Gang Tan. https://arxiv.org/abs/2611.35150
   - *ADL Takeaway:* Establishes structural trust boundaries when agents must act on untrusted external data rather than relying on prompt instructions alone.
5. **PvP: Intent-Conditioned Anomaly Detection Against Tool Poisoning Attacks in Agentic AI** — `arXiv:2612.05593` (2026). Authors: Max de Leeuw, Cristoffer Leite, Indika Kumara. https://arxiv.org/abs/2612.05593
   - *ADL Takeaway:* Frames MCP tool-poisoning detection around whether a call matches authorized intent—aligned with ADL traps `T20`–`T23` and `policyHash` authorization scoping.
6. **OverReach: Permitted MCP Tool Calls That Reach Beyond the Grant** — `arXiv:2612.04826` (2026). Author: Nguyen Tran Thanh Lam. https://arxiv.org/abs/2612.04826
   - *ADL Takeaway:* Shows that simply allowlisting a tool or contract name still permits over-reaching downstream effects—directly validating ADL trap `T42` (USDC Contract Allowlist Spender-Arg Bypass) and effect-bound licensing.
7. **Uncovering Device-Effect Authorization Inconsistencies in MCP-Based IoT Systems** — `arXiv:2612.05686` (2026). Authors: Boyang Ma, Jinku Li, Ming Li, Jiasi Weng, Yue Zhang. https://arxiv.org/abs/2612.05686
   - *ADL Takeaway:* Proves authorizing an invocation does not guarantee safe downstream state transitions—reinforcing ADL's calldata-level and outcome-level verification.
8. **SudoBench: A Contextual Authorization Benchmark for LLM Agents** — `arXiv:2611.35886` (2026). Authors: Vincent Siu, Tianneng Shi, Shangding Gu, Zhun Wang, Dawn Song, Chenguang Wang. https://arxiv.org/abs/2611.35886
   - *ADL Takeaway:* Exposes how existing agent runtimes conflate message delivery with authority—underscoring the need for verifiable, revocable KYA authorization proofs like ADL.
