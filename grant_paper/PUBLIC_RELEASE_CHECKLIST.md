# ClearLane (ADL) Public GitHub Release & `$0` Arc Testnet Deploy Runbook

> **Studio:** Autospark Labs (`@autosparklabs`)  
> **Network:** Circle Arc Testnet (`chainId: 5042002`) · **RPC:** `https://rpc.testnet.arc.io` · **Explorer:** `https://explorer.testnet.arc.io` · **Faucet:** `https://faucet.circle.com`

---

## 1. Secrets & PII Hygiene (Zero Leaks Before Public GitHub Push)
- [ ] Confirm `.env` is **NEVER** staged or committed (`git status --ignored` shows `.env` ignored; `.env.example` contains placeholders only).
- [ ] Confirm `.autopilot.lock`, `contracts/out/`, `contracts/cache/`, and `contracts/broadcast/` are ignored via `.gitignore`.
- [ ] Exclude or sanitize historical local-dev artifacts (`docs/archive/` and local timeout receipt `reports/adl_81b9b2fc08c929.*`) before pushing.
- [ ] Run the clean leak scan (must return zero matches in tracked files):
  ```bash
  grep -rnE "/home/|@gmail\.com|sk-|gsk_|nvapi-|AIza" --exclude-dir=.git --exclude-dir=out --exclude-dir=cache --exclude-dir=__pycache__ --exclude=.env .
  ```

## 2. Reproducible Verification Suite (Must All Pass From Clean Clone)
- [ ] **Python Engine, Anti-Cheat & ClearLane Extension Suite (`41/41`):**
  ```bash
  python3 -m unittest discover -s tests -v
  ```
- [ ] **Foundry Smart Contract Unit, Fuzz & Invariant Suite (`18/18` · `1,536` fuzz runs · `2,048` invariant calls):**
  ```bash
  forge test --root contracts -vv --gas-report
  ```

## 3. `$0` Arc Testnet (`5042002`) Deploy Runbook (High-Leverage Pre-Submission Proof)
> **Security Rule (Circle `use-arc` Standard):** Use a **brand-new throwaway testnet-only key** stored in Foundry's encrypted keystore — **NEVER** pass `--private-key` on the command line and **NEVER** reuse a personal wallet.

1. **Generate a fresh throwaway testnet deployer address** (run in your terminal; save the address, never commit the key):
   ```bash
   cast wallet new
   cast wallet import clearlane-testnet --interactive
   ```
   *(You can optionally create a second throwaway address for `ADL_INITIAL_VALIDATOR` so owner and validator are separated from Day 1.)*
2. **Claim free Arc Testnet gas USDC (`$0`):**
   - Go to **https://faucet.circle.com** → select **Arc Testnet** → paste your throwaway `clearlane-testnet` address.
   - Verify balance via `cast balance <DEPLOYER_ADDRESS> --rpc-url https://rpc.testnet.arc.io`.
3. **Dry-run first (zero broadcast), then broadcast to Arc Testnet (`5042002`):**
   ```bash
   # Dry-run simulation (verifies chainId == 5042002 lock & gas):
   ADL_INITIAL_OWNER=<OWNER_ADDR> ADL_INITIAL_VALIDATOR=<VALIDATOR_ADDR> \
   forge script --root contracts script/DeployADLLicenseGate.s.sol \
     --rpc-url https://rpc.testnet.arc.io --account clearlane-testnet

   # Live Arc Testnet broadcast (only after dry-run succeeds):
   ADL_INITIAL_OWNER=<OWNER_ADDR> ADL_INITIAL_VALIDATOR=<VALIDATOR_ADDR> \
   forge script --root contracts script/DeployADLLicenseGate.s.sol \
     --rpc-url https://rpc.testnet.arc.io --account clearlane-testnet --broadcast
   ```
4. **Paste the live explorer proof** (`https://explorer.testnet.arc.io/address/<CONTRACT_ADDR>`) into `grant_paper/QUESTBOOK_APPLICATION_DRAFT.md` (lines 8 & 95).

## 4. Clean Public GitHub Push (Human-Gated)
```bash
git init -b main
git add .
git status   # Confirm .env, docs/archive/ (if excluded), and local caches are NOT staged!
git commit -m "Initial public release: ClearLane (ADL) proving ground, 42/42 benchmark, and Foundry-verified ADLLicenseGate"
```
