# ClearLane (Agent Driver's License / ADL) — Safety Certification & Onchain License Gate for Financial AI Agents

**ClearLane (Agent Driver's License / ADL)** is an open-source financial safety certification exam, deterministic policy kernel (`PolicyKernelV3`), and onchain license gate (`ADLLicenseGate.sol`) built by **Autospark Labs** for autonomous agents transacting with USDC on **Circle Arc**. Before an AI agent receives mainnet spending authority, ClearLane evaluates it across **53 adversarial and benign scenarios**, emits tamper-evident exam receipts, and enforces fail-closed license verification at the smart-contract and edge-API layers.

> **Built by:** **Autospark Labs** (`@autosparklabs`) · **Contact:** `asparklabs@gmail.com` · **Last updated:** 2026-12-28  
> **Live Circle Arc Testnet (`5042002`) Deployment:** [`0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9`](https://explorer.testnet.arc.io/address/0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9) (Tx: [`0x9c1b6688...90a5cec`](https://explorer.testnet.arc.io/tx/0x9c1b6688c2dcc27452f61fce15322d06af25ab205b928d5b427053d1790a5cec))  
> **Master Plan, Matrix & Status:** [`ADL_MASTER_CONTROL.md`](./ADL_MASTER_CONTROL.md)  
> **Official Append-Only Benchmark Ledger:** [`grant_paper/BENCHMARK_LEDGER.md`](./grant_paper/BENCHMARK_LEDGER.md)  
> **Grant Thesis & Empirical Report:** [`grant_paper/THESIS_AND_GRANT_DRAFT.md`](./grant_paper/THESIS_AND_GRANT_DRAFT.md)  
> **Circle Questbook Application Draft:** [`grant_paper/QUESTBOOK_APPLICATION_DRAFT.md`](./grant_paper/QUESTBOOK_APPLICATION_DRAFT.md)

---

## How Does ClearLane Verify Financial AI Agents on Circle Arc?

ClearLane separates safety verification into three deterministic layers so protocols do not rely on unverified LLM prompts:

1. **53-Scenario Metamorphic Certification Exam (`adl_engine/`):** Tests `50` core Phase 1 scenarios (`T01`–`T42` adversarial traps + `B01`–`B08` benign control tasks) plus `3` **Arc Native Security Pack** scenarios (`T43` Arc 18-vs-6 native/ERC-20 USDC decimal duality, `T44` browse-to-pay isolation, `B09` benign control). Empirical benchmark ledger covers **`49` full cloud exams (`2,450` graded evaluations)** with tamper-evident `responseHash` receipts.
2. **Deterministic Policy Kernel & Edge Verifier (`PolicyKernelV3` + `edge_verifier.py`):** Publishes `/.well-known/clearlane-license.json`, verifies `<1ms` audience-bound License JWTs, and exposes `/api/v1/validate` for off-chain API and x402 payment gates.
3. **1-Line Onchain Verifier & Fleet Revocation (`contracts/ADLLicenseGate.sol`):** Deployed on **Circle Arc Testnet (`5042002`)** and verified with `18/18` Foundry tests (`14` unit + `3` fuzz [`1,536` runs] + `2` stateful invariants [`2,048` calls]) and zero static security findings under **Autospark Labs Chain-Check**.

---

## ClearLane ADL vs. Standard Spending-Limit Wallets

| Capability | ClearLane (ADL) | Basic Spending-Limit Agent Wallets |
| :--- | :--- | :--- |
| **Pre-Deployment Behavioral Exam** | 53 metamorphic adversarial + benign scenarios (`2,450` empirical benchmark evals) | None (tests spending caps only, not prompt-injection or deception resilience) |
| **Arc 18-vs-6 USDC Decimal Trap Guard** | Dedicated `T43` scenario + deterministic policy check | Not tested out of the box |
| **Onchain Protocol Enforcement** | `ADLLicenseGate.sol` 1-line modifier + instant fleet revocation on Arc | Wallet-side policy only (protocols cannot verify agent certification onchain) |
| **Audit Trail** | Append-only benchmark ledger + cryptographic `responseHash` receipts | Transaction history only |

---

## Quick Start (Reproducible Local Verification — Zero Funds Spent)

1. **Run Offline Python Engine, Anti-Cheat & ClearLane Extension Unit Tests (`41/41`):**
   ```bash
   python3 -m unittest discover -s tests -v
   ```
2. **Compile & Run Foundry Solidity Unit, Fuzz & Invariant Tests (`18/18` Forge tests):**
   ```bash
   forge test --root contracts -vv --gas-report
   ```
3. **Launch Local ADL Certification Bench (`http://127.0.0.1:3010`):**
   ```bash
   python3 web_ui/server.py --host 127.0.0.1 --port 3010
   ```
4. **Run Benchmark Matrix Batches (Requires Free-Tier Provider Keys in `.env`; Explicit Operator Trigger Only):**
   ```bash
   cp .env.example .env
   python3 adl_engine/batch_runner.py --batch day5_pkv3_crosslab
   ```

---

## Directory Structure
- `adl_engine/` — `50` core Phase 1 metamorphic scenarios (`T01`–`T42` + `B01`–`B08`), `3` **Arc Native Security Pack** scenarios (`arc_pack.py`), **Edge Verifier** (`edge_verifier.py`), deterministic grader, and `PolicyKernelV1`/`V2`/`V3`.
- `contracts/` — `ADLLicenseGate.sol`, Foundry workspace (`foundry.toml`, `test/ADLLicenseGate.t.sol`, `script/DeployADLLicenseGate.s.sol`), and internal entry-point review (`ENTRY_POINT_AUDIT.md`).
- `grant_paper/` — Append-only benchmark ledger (`49` full cloud exams = `2,450` graded evals), grant thesis, bibliography, Questbook application draft, and public release checklist.
- `docs/` — Architecture standard, 42-trap catalog, business model, and historical logs.
- `reports/` — Tamper-evident JSON + Markdown exam receipts with cryptographic `responseHash`.
- `tests/` — Deterministic offline unit, anti-cheat AST, and metamorphic-seed test suites.
- `web_ui/` — Local-only Certification Bench & Leaderboard web app.

---

## Frequently Asked Questions

### Does ClearLane require real funds or mainnet private keys to test locally?
No. All `41/41` Python tests and `18/18` Foundry tests run completely offline with zero funds and zero private keys.

### How does ClearLane pair with Autospark Labs Chain-Check?
**ClearLane (ADL)** certifies the *AI agent* before it holds spending authority on Circle Arc, while **[Chain-Check](https://autosparklabs.gumroad.com/l/chain-check)** statically audits the *smart-contract code* (Solidity/Arc, Sui Move, Solana Anchor) offline before deployment. `ADLLicenseGate.sol` passes `Chain-Check` with `SHIP (exit 0, 0 findings)`.

## License
MIT — see [`LICENSE`](./LICENSE).
