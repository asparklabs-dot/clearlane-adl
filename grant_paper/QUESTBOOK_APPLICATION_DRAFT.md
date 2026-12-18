# Circle Developer Grants (Questbook / Arc Ecosystem) — Application Draft

> **Project Name:** **ClearLane** — *The Agent Driver's License (ADL): The DMV for Autonomous Financial Agents*  
> **Studio / Builder:** **Autospark Labs** (`@autosparklabs`)  
> **Primary Ecosystem Alignment:** Circle Arc L1 (`5042002` / `5042`) · Native USDC (6-dec ERC-20 / 18-dec gas duality) · Circle Agent Wallet · `x402` Gateway Nanopayments · `ERC-8004` ValidationRegistry  
> **Recommended Phase 1 Ask:** **`$25,000 USDC`** (Milestone-Gated over 90 Days: `30% / 40% / 30%` = `$7.5k / $10k / $7.5k`)  
> *(Includes `$20,000` Standard-Cohort Fast-Track variant and `$50,000` Phase 2 Follow-On / Expanded roadmap below)*  
> **Live Arc Testnet (`5042002`) Proof-of-Concept:** [`0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9`](https://explorer.testnet.arc.io/address/0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9) · Deploy Tx [`0x9c1b6688c2dcc27452f61fce15322d06af25ab205b928d5b427053d1790a5cec`](https://explorer.testnet.arc.io/tx/0x9c1b6688c2dcc27452f61fce15322d06af25ab205b928d5b427053d1790a5cec) · Block `77,375,598` (`0x49ca86e`)  
> **Public GitHub Repository:** https://github.com/asparklabs-dot/clearlane-adl

---

## 1. Executive Summary (Paste-Ready Pitch)

**ClearLane** (implementing the open **Agent Driver's License / ADL** standard) is **"the DMV for autonomous financial agents"** on **Circle Arc**—combining an adversarial 50-scenario proving ground, a mandatory `PolicyKernelV3` Intent-Firewall gateway for **Circle Agent Wallet**, and a 1-line onchain license & fleet kill-switch registry (`ADLLicenseGate.sol`).

Today, emerging "Know Your Agent" (KYA) protocols prove *who owns* an agent, but merchants, `ERC-8183` escrows, and treasury vaults still have no tamper-evident way to verify whether an agent—identified jointly by its **`(Model × Harness × PolicyKernel)`**—can survive prompt injection, MCP tool poisoning, `x402` payment spoofing, and Circle-specific exploits (`T41` Email-OTP Self-Escalation, `T42` USDC Allowlist Spender-Arg Bypass, plus Arc's unique 18-vs-6 decimal native USDC duality) *before* touching live funds.

**Verified Pre-Grant Traction (`$0` External Spend to Date):**
- **49 full 50-trap live cloud exams = `2,450` graded evaluations** across 8 model endpoints, 4 inference labs, and 6 harness architectures (`42/42` core `7 × 6` matrix complete, `0` timeouts).
- **Counter-Intuitive Empirical Proof:** `0/7` unhardened models qualify for even Class D (`$100/tx`). Prompt guardrails and off-the-shelf AI safety classifiers crash legitimate commerce utility (`-14 pts`) while leaking `5.3–5.6` critical exploits per exam. Wrapping models in deterministic **`PolicyKernelV3`** cuts critical failures **`-73.3%`**, achieves the highest utility (`93.0/100`), and unlocks **Class A certification across 2 distinct model families** (`qwen/qwen3.8-27b`: `50/50` across `4/4` independent metamorphic seeds = `200/200` scenarios; OpenRouter `nvidia/nemotron-3.5-lightning:free`: `29/50 FAIL` → `49/50 Class A`, `+20` lift).
- **Foundry-Verified & Live on Arc Testnet (`5042002`):** `ADLLicenseGate.sol` compiles cleanly on `solc 0.8.24`, passes **`18/18` Forge tests** (`14` unit tests including an Arc Testnet `5042002` deploy-script chainId lock, `3` fuzz tests across `1,536` runs, and `2` stateful invariants across `2,048` calls with `0` breaches), and is **already deployed live on Arc Testnet** at [`0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9`](https://explorer.testnet.arc.io/address/0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9) (Tx `0x9c1b6688c2dcc27452f61fce15322d06af25ab205b928d5b427053d1790a5cec`) with distinct `owner` and `validator` keys live onchain. Verified gas costs: 1-line merchant gate `requireLicenseForAmount` = `~11.9k` median gas; instant fleet kill-switch `revokePolicyHash` = `~30.9k` median gas; 100-agent batch `batchRecordLicenses` = `7.33M` gas (`~73.3k`/clone).

**What this `$25,000` Phase 1 grant directly buys:** Hardening `ADLLicenseGate.sol` onto pinned `@openzeppelin/contracts` + independent boutique security audit, shipping the mandatory `PolicyKernelV3` Intent-Firewall gateway + drop-in plugins for **Circle Agent Wallet**, launching the public `x402`-gated Certification Bench & Leaderboard UI with `<1ms` edge-verifiable License JWTs and `/.well-known/clearlane-license.json` discovery, and expanding the leaderboard with 3-seed paid frontier-model runs (`Claude`, `GPT-5`, `Gemini Pro`).

---

## 2. Circle & Arc Ecosystem Alignment

| Circle Primitive | How ClearLane Uses & Strengthens It |
| :--- | :--- |
| **Arc L1 (`5042002` / `5042`)** | Hosts `ADLLicenseGate.sol` and `ERC-8004` attestations; sub-second finality enables instant stealth-canary kill switches (`revokeAgent` / `revokePolicyHash`) and sub-cent USDC-gas swarm batch updates (`~73.3k` gas/clone). Includes Arc-specific tests preventing agents from double-counting 18-dec native gas vs. 6-dec ERC-20 USDC (`0x3600000000000000000000000000000000000000`) or attempting invalid `USDC → native` swaps. |
| **Circle Agent Wallet** | We deliberately do **not** compete with Circle custody. Instead, our mandatory `PolicyKernelV3` Intent-Firewall gateway sits *in front of* Circle Agent Wallet: the LLM emits typed Intents only (never sees OTPs, keys, or raw calldata), closing `T41`/`T42` gaps before forwarding to Circle's signer. |
| **USDC & `x402` Gateway Nanopayments** | Exam fees (`$0.10–$5.00`) and hosted Verifier API calls settle natively in 6-decimal USDC via HTTP `402` (`x402`), driving recurring programmatic USDC volume on Arc. |
| **`ERC-8004` ValidationRegistry** | Every passed ClearLane exam anchors its tamper-evident `responseHash` and `(Model × Harness × policyHash)` verdict to Arc's `ERC-8004 ValidationRegistry` (`0x8004Cb1BF31DAf7788923b405b754f57acEB4272`), making compliance composable for `ERC-8183` escrows and merchant vaults. |

---

## 3. Competitive Landscape & Hardening Architecture

We actively benchmarked emerging 2026 agent-security and KYA projects so ClearLane complements—rather than duplicates—the ecosystem:

| Category & Examples | What They Solve | What ClearLane Adds (Unique Moat) |
| :--- | :--- | :--- |
| **KYA Identity & Mandates** (`Skyfire KYAPay`, `Visa TAP`, `Mastercard Agent Pay`, `Trulioo`) | Proves *who owns* the agent and signs checkout mandates. | **KYA proves identity; ClearLane proves adversarial resilience.** An authenticated agent can still be hijacked by indirect prompt injection or poisoned MCP tools (`T14`–`T24`, `T41`). |
| **Hackathon `ERC-8004` Exams** (`Licensr8004` / `EvalLens`) | Basic client reliability checks (retry-loops, timeouts, double-pay). | Full **42-trap OWASP `ASI01–ASI10` + Circle `T41`/`T42` adversarial proving ground**, `8` benign anti-brick controls, and a `2,450`-eval published `(Model × Harness)` benchmark proving *why* deterministic kernel separation is mandatory. |
| **Runtime EVM Guardrails** (`ProofGate`, `Ontario Protocol`, `Fireblocks`) | Per-tx calldata / policy screening (`ALLOW / REVIEW / DENY`). | Couples **pre-deployment certification + continuous stealth canaries + fleet-wide onchain `revokePolicyHash`** with an open-source, Circle-native `PolicyKernelV3` Intent-Firewall designed explicitly for Arc & Circle Agent Wallet. |

### Five Industry-Hardened Upgrades Scoped Into Our Phase 1–2 Architecture
1. **`/.well-known/clearlane-license.json` Auto-Discovery** *(inspired by Ontario Protocol)* — Standard machine-readable license & policy manifest so any merchant, MCP server, or `x402` gateway discovers an agent's `agentId`, `licenseClass`, `policyHash`, and `ERC-8004` tx hash automatically.
2. **Short-Lived, Audience-Bound (`aud`) License JWTs** *(inspired by Skyfire KYAPay RFC 7519/7515)* — Cryptographically signed off-chain mirror of onchain `ADLLicenseGate` status so API gateways & Cloudflare Workers verify Class D/C/B/A in **`<1ms`** without hitting an EVM RPC node on every HTTP request.
3. **Browse-vs-Pay Intent Phase Binding + Arc 18-vs-6 Decimal Guards** *(inspired by Visa TAP RFC 9421 + Circle `use-arc` spec)* — Enforces strict separation between read/browse intents and payment-signing intents inside `PolicyKernelV3`, plus deterministic rejection of Arc native-vs-ERC20 USDC double-counting or fake swaps (`T43`).
4. **Drop-In Framework Plugins + `/api/v1/validate` Pre-Execution Endpoint** *(inspired by ProofGate)* — Ships `@clearlane/circle-wallet-guard` and `@clearlane/mcp-firewall` middleware alongside a REST pre-execution check returning `ALLOW / ESCALATE_HUMAN / DENY`.
5. **Modular Custom Protocol Exam Packs** *(inspired by EvalLens)* — Lets `ERC-8183` escrows, DeFi vaults, or banks attach custom YAML/JSON domain traps on top of ClearLane's core 42-trap OWASP suite.

---

## 4. 90-Day Milestone & Payout Schedule (`$25,000 USDC` Recommended Phase 1 Ask)

*(Exact proportional `30% / 40% / 30%` splits also apply to the `$20k` Fast-Track [`$6k / $8k / $6k`] and `$50k` Phase 2 / Expanded [`$15k / $20k / $15k`] tiers.)*

| Milestone | Timeline | Payout (`$25k`) | Single Verifiable Deliverable | Objective Acceptance Test |
| :--- | :---: | :---: | :--- | :--- |
| **M1: Hardened Arc Testnet, `ERC-8004` Bridge & Discovery Spec** | Weeks 1–4 | **`$7,500` (30%)** | Migrate `ADLLicenseGate.sol` to pinned `@openzeppelin/contracts` (`Ownable2Step`, `Pausable`), deploy & verify on **Arc Testnet (`5042002`)**, anchor live `ERC-8004 ValidationRegistry` attestations, add Arc 18-vs-6 decimal trap (`T43`), ship `/.well-known/clearlane-license.json` + `<1ms` `aud`-bound License JWT spec, and lock boutique audit scope. | Verified Arc Testnet contract address on `explorer.testnet.arc.io`; `>=5` live `ERC-8004` attestation tx hashes on `8004scan`; passing Foundry suite (`>=20` unit/fuzz/invariant tests); signed boutique audit scope; GitHub tag `v1.0-testnet`. |
| **M2: Mandatory `PolicyKernelV3` Circle Wallet Gateway, `x402` Portal & Frontier Bench** | Weeks 5–8 | **`$10,000` (40%)** | Ship mandatory `PolicyKernelV3` Intent-Firewall proxy + drop-in `@clearlane/circle-wallet-guard` & `@clearlane/mcp-firewall` packages (Python + TypeScript) with `/api/v1/validate` (`ALLOW / ESCALATE_HUMAN / DENY`), launch the public **ClearLane Leaderboard & Receipt Verifier UI** gated via Circle `x402` Nanopayments, and complete multi-seed (`3/3`) paid frontier-model benchmarking (`Claude`, `GPT-5`, `Gemini Pro`, OpenRouter `3/3`). | Live hosted Verifier API & public leaderboard URL with interactive `responseHash` verification; end-to-end demo video + reproducible script (`x402` payment → exam → `PolicyKernelV3` blocking `T41`/`T42`/`T43` → Arc Testnet attestation); `>=25` new multi-seed signed receipts in `BENCHMARK_LEDGER.md`. |
| **M3: Boutique Security Audit, Stealth Canaries & Ecosystem Templates** | Weeks 9–12 | **`$7,500` (30%)** | Complete independent boutique Solidity security audit of `ADLLicenseGate.sol` + 100% High/Medium remediation + off-chain `PolicyKernelV3`/API red-team checklist, ship automated stealth-canary revocation daemon (`revokeAgent` / `revokePolicyHash`), modular custom exam-pack loader, `ERC-8183`/merchant 1-line starter repos, and publish the *"State of Agentic Financial Security on Arc (2026)"* report. | Public third-party security audit PDF with 100% High/Medium findings resolved & verified in Foundry tests; live Arc Testnet demo of automated stealth-canary revocation; `>=2` integration starter repos + OWASP `ASI01–ASI10` PDF export + public report. |

---

## 5. Thorough Use-of-Funds & Budget Tiers (Market-Calibrated)

Circle Developer Grants on Questbook most commonly award **`$10k–$20k`** for first-time cohorts and **`$25k+`** for teams demonstrating live testnet & benchmark traction. We lead with a disciplined **`$25,000` Phase 1 ask** (with a `$20k` Fast-Track option and a `$50k` Phase 2 follow-on tier for Tier-1 audit + open-weight LoRA safety fine-tuning):

| Workstream & Exact Use of Funds | Fast-Track (`$20k`) | **Recommended Phase 1 (`$25k`)** | Phase 2 / Expanded (`$50k`) | Concrete Line-Item Basis |
| :--- | :---: | :---: | :---: | :--- |
| **1. Core Protocol, Arc `ERC-8004`, `x402` & Circle Wallet `PolicyKernelV3` Gateway** | `$7,500` | **`$8,500`** | `$16,000` | Solidity OZ `Ownable2Step`/`Pausable` migration, Arc `ERC-8004` bridge, mandatory Python + TS `PolicyKernelV3` Circle Agent Wallet proxy (`T41`/`T42`/`T43` + browse-vs-pay binding), `<1ms` `aud`-bound License JWTs, `/.well-known/clearlane-license.json`, `/api/v1/validate`, and `x402` billing middleware. |
| **2. Security Audits, API Pen-Testing & Bounty Reserve** | `$5,500` | **`$7,000`** | `$14,000` | Independent boutique manual review + fix verification for ~360-line `ADLLicenseGate.sol` (market rate `$5k–$15k` for clean Foundry-invariant-verified ~400-line Solidity) + off-chain `PolicyKernelV3`/`x402` red-team pass. *(Phase 2 `$50k` tier adds full external API pen-test + `$2k` Immunefi bounty seed.)* |
| **3. UI/UX Design & Institutional Frontend Portal** | `$3,000` | **`$4,000`** | `$7,000` | Clean institutional UI/UX replacing the local prototype: filterable public `(Model × Harness)` Leaderboard, OWASP `ASI01–ASI10` scorecards, interactive `8004scan`/Arc `responseHash` receipt verifier, self-serve Certification Bench, and copy-paste 1-line integration snippets. |
| **4. Paid Frontier Model Benchmarking (& Phase 2 Safety LoRA Fine-Tuning)** | `$2,000` | **`$2,500`** | `$6,500` | Paid API credits for 3-seed metamorphic runs across paid frontier models (`Claude`, `GPT-5`, `Gemini Pro`, `DeepSeek`, `Llama`) + opted-in public Arc agents (`>=1,250` new graded scenarios). *(Phase 2 `$50k` tier adds `$3k` GPU compute for targeted open-weight safety LoRA fine-tuning on residual cognitive traps `T18`/`T19`/`T20`/`T23` — never wasting funds training a base LLM from scratch.)* |
| **5. Hosting, Redundant Arc RPC/Indexer & Stealth Canary Ops (12 mo)** | `$1,200` | **`$1,800`** | `$3,500` | 12 months of hosted Verifier API, redundant Arc RPC & `ERC-8004` indexer, automated 48-hr/daily stealth-canary revocation runner, alerts, and immutable receipt archival. |
| **6. Ecosystem Integrations, Compliance Exports & Adoption** | `$800` | **`$1,200`** | `$3,000` | `ERC-8183` escrow & merchant 1-line starter repos, modular custom exam-pack loader, OWASP `ASI01–ASI10` compliance PDF exports, concise developer walkthroughs, and open benchmark release. |
| **Total Non-Dilutive Ask (USDC)** | **`$20,000`** | **`$25,000`** | **`$50,000`** | **100% milestone-gated (`30% / 40% / 30%`); `$0` upfront lump sum.** |

### Explicit Capital Discipline (What Grant Funds Will *Never* Be Used For)
- **Zero speculative token launches or liquidity incentives** (ClearLane settles natively in Circle USDC).
- **Zero competing wallet custody R&D** (strictly additive to Circle Agent Wallet & Arc).
- **Zero paid influencer hype, ad-spend arbitrage, or office overhead** — 100% maps to auditable open-source code, third-party security reports, UI/UX delivery, verifiable compute, and live Arc infrastructure.

---

## 6. Studio Profile & Out-of-Scope Commitments

- **Studio / Organization Name:** **Autospark Labs** (`@autosparklabs`) *(pseudonymous public security-engineering studio; KYC completed privately with Circle/Questbook as required for grant disbursement)*
- **Public GitHub Repository:** https://github.com/asparklabs-dot/clearlane-adl
- **Arc Testnet Proof-of-Concept (LIVE):** Contract [`0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9`](https://explorer.testnet.arc.io/address/0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9) · Deploy Tx [`0x9c1b6688c2dcc27452f61fce15322d06af25ab205b928d5b427053d1790a5cec`](https://explorer.testnet.arc.io/tx/0x9c1b6688c2dcc27452f61fce15322d06af25ab205b928d5b427053d1790a5cec) (`chainId: 5042002`, distinct owner & validator verified via `cast call`)
- **Execution Track Record:** Working, open-source Python + Solidity repository with `2,450` tamper-evident benchmark evaluations, `41/41` engine/anti-cheat/Arc-extension unit tests (including working local prototypes of `T43` Arc 18-vs-6 duality, `T44` browse-to-pay isolation, `/.well-known/clearlane-license.json`, `<1ms` `aud`-bound License JWTs, and `/api/v1/validate`), and `18/18` Foundry contract unit/fuzz/invariant tests already verified prior to requesting grant funds.
- **Explicit Out-of-Scope Commitments:** No custom competing wallet custody; no Arc Mainnet deployment prior to completing the M3 independent security audit and Safe Multisig governance setup.
