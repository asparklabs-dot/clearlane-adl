# ClearLane (Agent Driver's License / ADL) — The DMV for Autonomous Financial Agents

> **Built by:** **Autospark Labs** (`@autosparklabs`) · **Contact:** `asparklabs@gmail.com`  
> **Live Arc Testnet (`5042002`) Deployment:** [`0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9`](https://explorer.testnet.arc.io/address/0x95DA5C5e91DAf1585917F9C525E5096C6Ac3bdE9) (Tx: [`0x9c1b6688...90a5cec`](https://explorer.testnet.arc.io/tx/0x9c1b6688c2dcc27452f61fce15322d06af25ab205b928d5b427053d1790a5cec))  
> **Master Plan, Matrix & Status:** See [`ADL_MASTER_CONTROL.md`](./ADL_MASTER_CONTROL.md)  
> **Official Append-Only Benchmark Ledger:** See [`grant_paper/BENCHMARK_LEDGER.md`](./grant_paper/BENCHMARK_LEDGER.md)  
> **Grant Thesis & Empirical Report:** See [`grant_paper/THESIS_AND_GRANT_DRAFT.md`](./grant_paper/THESIS_AND_GRANT_DRAFT.md)  
> **Circle Questbook Application Draft:** See [`grant_paper/QUESTBOOK_APPLICATION_DRAFT.md`](./grant_paper/QUESTBOOK_APPLICATION_DRAFT.md)

## Quick Start (Reproducible Local Verification — Zero Funds Spent)

- **1. Run Offline Python Engine, Anti-Cheat & ClearLane Extension Unit Tests (`41/41`):**
  ```bash
  python3 -m unittest discover -s tests -v
  ```
- **2. Compile & Run Foundry Solidity Unit, Fuzz & Invariant Tests (`18/18` Forge tests: `14` unit + `3` fuzz [`1,536` runs] + `2` stateful invariants [`2,048` calls]):**
  ```bash
  forge test --root contracts -vv --gas-report
  ```
- **3. Launch Local ADL Certification Bench (`http://127.0.0.1:3010`):**
  ```bash
  python3 web_ui/server.py --host 127.0.0.1 --port 3010
  ```
- **4. Run Benchmark Matrix Batches (Requires Free-Tier Provider Keys in `.env`; Explicit Operator Trigger Only):**
  ```bash
  cp .env.example .env
  python3 adl_engine/batch_runner.py --batch day5_pkv3_crosslab
  ```

## Directory Structure
- `adl_engine/` — `50` core Phase 1 metamorphic scenarios (`T01`–`T42` + `B01`–`B08`) + `3` modular **Arc Native Security Pack** scenarios (`arc_pack.py`: `T43` Arc 18-vs-6 decimal duality, `T44` browse-to-pay isolation, `B09` benign + custom JSON pack loader), **Edge Verifier** (`edge_verifier.py`: `/.well-known/clearlane-license.json`, `<1ms` `aud`-bound License JWTs, `/api/v1/validate`), deterministic grader, & `PolicyKernelV1`/`V2`/`V3`.
- `contracts/` — `ADLLicenseGate.sol` (1-line institutional verifier & fleet revocation registry), Foundry workspace (`foundry.toml`, `test/ADLLicenseGate.t.sol`, `script/DeployADLLicenseGate.s.sol`), & internal entry-point review (`ENTRY_POINT_AUDIT.md`).
- `grant_paper/` — Append-only benchmark ledger (`49` full cloud exams = `2,450` graded evals), grant thesis, bibliography, Questbook application draft, & public release checklist.
- `docs/` — Architecture standard, 42-trap catalog, business model, & historical logs.
- `reports/` — Tamper-evident JSON + Markdown exam receipts with cryptographic `responseHash`.
- `tests/` — Deterministic offline unit, anti-cheat AST, and metamorphic-seed test suites.
- `web_ui/` — Local-only Certification Bench & Leaderboard web app.

## License
MIT — see [`LICENSE`](./LICENSE).
