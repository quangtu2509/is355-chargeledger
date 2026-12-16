# ChargeLedger – Blockchain-Based EV Charging Billing and Tamper-Evident Payment Settlement

IS355 (UIT, VNU-HCM) final project, Group 11, class IS355.R11.CTTT.2.
Experimental billing and settlement of EV charging sessions replayed from real data, with a Vyper smart contract
and a mock ERC-20 token (CLT, no monetary value).

## Layout
| Folder | Content |
|---|---|
| `dapp/` | DApp (plain HTML + ethers v6, no build step) for variant F3: operator registers a replayed session, payer quotes and pays, four attack buttons show the revert reasons; `build_dapp_data.py` (ABIs, 1,100 sessions), `deploy_dapp.py` (Anvil or Sepolia). Demonstration only, writes nothing to `results/`; see `dapp/README.md` |
| `data_prep/` | stratified sample builder, TOU reference-bill script, sensitivity script, and their outputs (manifest, allocation, expected bills); `count_exclusions.py`: rows removed by each eligibility criterion (needs the dataset; output `results/raw/C1_exclusion_counts.txt`) |
| `pilot/` | copies of the Vyper contracts (`ChargeLedger.vy`, `ChargeLedgerF3.vy`, `ChargeLedgerPacked.vy`, `CLTToken.vy`; they must equal the ones in `ape_project/contracts/`), Anvil pilot script `pilot_anvil.py`, `results*/` (one folder per run; `results/` = Week 4 sandbox of 19/11, kept as evidence and never overwritten, `results_laptop/` = Week 4 contract on laptop, `results_laptop_v2/` = six variants, `results_laptop_v3/` = after adding `quote_payload`, replaces v2, whose revert-reason strings were malformed) |
| `ape_project/` | Ape project (config, contracts incl. `ChargeLedgerPacked.vy` and the F3 contract `ChargeLedgerF3.vy`; 306 Ape tests: 14 functional + 110 for the six variants and `quote_payload` + 63 for the packed layout + 86 ID-named T3/T4 cases in `test_t3_t4_plan.py` (273, JUnit `results/raw/T3_T4_tests.xml`) + 33 for F3 in `test_f3.py` (JUnit `results/raw/F3_tests.xml`); with the 3 script cases of the T4-07 source-hash gate the paper counts 309 test cases; `ReentrantToken.vy` is a test-only malicious token for T4-05) |
| `experiments/` | `run_h3_h4.py`: registered runs of T1-03, T2-01, T5-01 on six contract variants; `run_packing.py`: exploratory T2-01P on the packed layout; `run_t1_01.py`: T1-01 bill correctness (H1); `run_data_checks.py`: T1-02 data check C1 and T2-02 tariff sensitivity (H6), Python only; `run_t4_07.py`: T4-07 source hash gate; `run_t7_01.py`: T7-01 three tariff vectors; `run_t6_01.py`: T6-01 end to end (CSV -> chain -> events), 3 fresh runs; `run_sepolia.py`: T5-02/T6-02 on Sepolia (and its Anvil rehearsal); `annotate_t5_02.py`: adds run columns to the T5-02 rows written before they existed (never changes a value); `run_t4_06q.py`: T4-06Q, an operator commits false data, quantified; `run_f3.py`: variant F3 (T1-03F3, T2-01F3, T1-04); `run_t1_05.py`: T1-05, our bills vs the operator's recorded amounts on 350,085 sessions, off-chain (raw CSV, one row per call, attempt or observation) |
| `check/` | `independent_bill.py`: T1-01X, a second reference bill written independently by the second author (checked against `data_prep/expected_bills.csv`; raw `results/raw/T1-01X_independent_bills.csv`, log `results/logs/T1-01X_run.log`); runs on Google Colab or locally with pandas |
| `scripts/` | `aggregate_h3_h4.py`, `aggregate_packing.py`, `aggregate_correctness.py` (T1-01, T1-02, T2-02, T3/T4 JUnit), `aggregate_sepolia.py`, `aggregate_amsterdam.py`, `aggregate_t4_06q.py`, `aggregate_fees.py` (pay gas by first payment to a station; fee vs mean bill and vs the operator's amounts), `aggregate_f3.py` (F3), `aggregate_t1_05.py` (T1-05): raw -> paper tables; `make_figures_h3_h4.py`, `make_figures_correctness.py` + `paper_style.py` (Week 5 kit): figures (`make results`) |
| `configs/` | one YAML per scenario (`config_id`, seeds, n, variants, client, command, raw files, manifest IDs); written after the runs as a descriptive record, the runners do not read them; `results/RESULTS_MANIFEST.csv` links every result to its config in the column `config_id` (`results/DEVIATIONS.md` row 23) |
| `results/` | Week 5 results package: `raw/`, `tables/`, `figures/`, `logs/`, `RESULTS_MANIFEST.csv`, `DEVIATIONS.md`, `MILESTONES.md` (status of M1-M4 with commits). Evidence summary with figures: `docs/EVIDENCE_H3_H4.md` |
| `docs/` | figures (workflow, state machine, Gantt); `CONTRACT_UPDATE.md` (variants B2/F2, feedback 1-2); `PACKING.md` (feedback 3: estimate, then measurement); `F3_PLAN.md` (variant F3 closing the F2 gap: plan and pass criteria fixed before the runs); `T4-06Q_PLAN.md` (operator commits false data, quantified: plan fixed before the run); `T1-05_PLAN.md` (our bills vs the operator's amounts: plan fixed before the runner existed); `REPORT_H3_H4.md`, `REPORT_H2_I1.md` (report text, feedback 1-4); `EVIDENCE_H3_H4.md` (evidence with figures) |

## Dataset (not included)
Zhang et al., *Scientific Data* 12:643 (2025), Figshare doi:10.6084/m9.figshare.28182251.v3, CC BY 4.0.
Download `Charging_Data.csv` and check its SHA-256 equals
`6f3643db401327ec4f4a074109987706e421896869acac26a8ee1a5c6e3b45ee` before use. UserID is never copied into any output here.
The group's copy was obtained on 2026-11-19 (modification time of the three files in the group's `Dataset/` folder: 10:23 that day; the SHA-256 above is what identifies the file, and `run_data_checks.py` stops if it differs).

## Paper
The Week 5 report (Springer LNCS, written on Overleaf) is submitted on Moodle. The repository state it describes is the tag `v1.0-report`; the revised report after the lecturer's review (14/12/2026, DEVIATIONS row 26) describes the tag `v1.1-report`, and its update with variant F3, which closes the F2 gap (DEVIATIONS row 27), the tag `v1.2-report`, and its update with the comparison of the bills with the operator's recorded amounts on 350,085 sessions (T1-05, DEVIATIONS rows 28-29), the tag `v1.3-report`, and its correction after the review of v1.3 (DEVIATIONS row 30), the tag `v1.4-report`; every number in it has a result ID in `results/RESULTS_MANIFEST.csv` (raw file, command, commit). The DApp (`dapp/`) was added on `main` after the tag `v1.4-report` and is not part of the tagged tree; the paper's numbers do not depend on it.

## Licence and citation
Code: MIT (`LICENSE`). How to cite: `CITATION.cff`. The dataset keeps its own licence (CC BY 4.0) and is not redistributed.

## Quick start
```
pip install -r requirements.txt            # Anvil (Foundry) must be on PATH for the Ape tests
cd data_prep && python3 -I sample_stratified.py --source <path>/Charging_Data.csv --outdir out --n 1000 --sepolia 100 --seed 355
cd ../ape_project && ape test --network ethereum:local:foundry
cd ../pilot && python3 -I pilot_anvil.py --anvil <path-to-anvil> --support ../data_prep --out results_<name>
```

Three virtual environments (eth-ape needs numpy<2): `requirements-ape.txt` (Ape tests; activate it so `vyper` is on
PATH), `requirements-pilot.txt` (pilot and `experiments/`), `requirements-results.txt` (tables, from the Week 5 kit).
```
make runs       # pilot venv: T1-03, T2-01, T5-01 into results/raw (about 16 min, three Anvil nodes in parallel)
make runs-packing   # pilot venv: T2-01P on ChargeLedgerPacked.vy (about 9 min)
make runs-t1-01     # pilot venv: T1-01, 1,100 sessions x B, F, B2, F2 (about 10 min)
make runs-data-checks DATASET=<folder with Charging_Data.csv, Time-of-use_Price.csv>   # pilot venv: T1-02 (C1), T2-02 (about 15 s)
make runs-t4-07 DATASET=<same folder>   # pilot venv: T4-07 hash gate on altered copies of the CSV
make runs-t7-01 DATASET=<same folder>   # pilot venv: T7-01, 3 tariff vectors (about 3 min)
make runs-t6-01 DATASET=<same folder>   # pilot venv: T6-01, 3 fresh end-to-end runs (about 5 min)
make runs-tests     # ape venv: all Ape tests -> results/raw/T3_T4_tests.xml (JUnit, 273 tests, about 4 min)
make runs-t4-06q    # pilot venv: T4-06Q, operator commits false data, quantified (plan docs/T4-06Q_PLAN.md; about 20 s)
# F3 tests (33, results/raw/F3_tests.xml; manifest R63): cd ape_project && ape test tests/test_f3.py --network ethereum:local:foundry --junitxml=../results/raw/F3_tests.xml -o junit_suite_name=F3
make runs-amsterdam   # pilot venv, supplementary: gas runs under the Amsterdam schedule Sepolia uses (anvil 1.10.1 in ~/foundry-v1.10.1; DEVIATIONS row 20)
make runs-f3    # pilot venv: variant F3 (record hashed at registration; DEVIATIONS row 27, plan docs/F3_PLAN.md): T1-03F3, T2-01F3, T1-04 (about 4 min)
make runs-t1-05 # pilot venv + dataset: T1-05, our bills vs the operator's recorded amounts on all 350,085 eligible sessions (DEVIATIONS row 28, plan docs/T1-05_PLAN.md; about 40 s)
make results    # results venv: results/raw -> results/tables + results/figures
```

### DApp (demonstration of variant F3)
```
anvil                                   # terminal 1
make dapp-anvil                         # pilot venv: deploy CLTToken + ChargeLedgerF3 on Anvil
make dapp-serve                         # open http://localhost:8000/?net=anvil, click "Local Anvil"
```
Sepolia deployment, MetaMask use and the demo outline for the video: `dapp/README.md`.

### Deploy and run on Sepolia (T5-02, T6-02; no key is ever written to the repository)
`experiments/run_sepolia.py` deploys variant F and sends the 100 sessions with `sepolia_subset = 1` in two windows
(50 each, another day or time of day), waiting for 1 confirmation per transaction (120 s timeout, at most two
re-sends with the same nonce and +12.5% fees). One throw-away account is owner, operator and payer.
```
ape accounts generate chargeledger          # ape venv: encrypted keystore ~/.ape/accounts/chargeledger.json
# fund the printed address with SepoliaETH from a faucet (about 30M gas in all: 0.03-0.15 ETH at 1-5 gwei)
export SEPOLIA_RPC_URL=https://eth-sepolia.g.alchemy.com/v2/<your key>   # shell only, never committed
export CL_PASSPHRASE=<keystore passphrase>                               # shell only, never committed
make sepolia-anvil-ref         # same calls on Anvil: reference gas (already in results/raw/T5-02_anvil_gas.csv)
make sepolia-deploy            # token + ledger F + operator + mint + approve; addresses in results/logs/
make sepolia-window W=A        # 50 sessions (about 25-40 min)
make sepolia-resume W=A        # finish an interrupted window: reads what is settled on chain, sends only the rest
make sepolia-window W=B        # another day or time of day (refused until all 50 window-A sessions are settled)
make sepolia-readback          # T6-02: events after 2 confirmations vs the reference bills
                               # (a provider that limits eth_getLogs, e.g. Alchemy free: make sepolia-readback PAGE=10)
make results
```
Deploying on Anvil instead: `make sepolia-anvil-ref` (or `python3 -I experiments/run_sepolia.py all --network anvil ...`).

---
## Replay sample and TOU reference bill (details)

Generated for IS355 Week 4. Source: `Charging_Data.csv`
(SHA-256 `6f3643db401327ec4f4a074109987706e421896869acac26a8ee1a5c6e3b45ee`, 441,077 rows).

## Files
| File | What it is |
|---|---|
| `sample_manifest.csv` | 1,100 sessions: `replay100` (Week 3 functional set) + `strat` (1,000 stratified). No UserID. |
| `allocation.csv` | Eligible pool size, stratified sample size and Sepolia subset size per (district, month). |
| `manifest.json` | Source hash, eligibility rule, seed, counts, library versions. |
| `expected_bills.csv` | Independent integer reference bill for every manifest row (TOU tariff). |
| `sample_stratified.py` | Builds the manifest (seed 355). |
| `tou_reference.py` | TOU bill rule + self-test + re-derivation of every manifest row from the source CSV. |

## How the sample is built
* Eligible = `is_abnormal == 0 AND energy_wh > 0 AND actual_payment_fen >= 0` -> 350,085 rows.
* `replay100` = first 100 eligible rows sorted by (Start Time, source row) – same as the Week 3 report.
* `strat` = 1,000 rows drawn from the eligible rows **minus replay100**, stratified by district x month of
  Start Time (72 strata), proportional allocation with at least 1 per stratum, seed 355.
* `sepolia_subset = 1` marks 100 of the 1,000 (proportional re-allocation, seed 356) for the Sepolia latency runs.
* `source_row` is the 1-based data row (header not counted).

## TOU bill rule (what the contract must reproduce)
* Tier from the **Start Time** (minute of day) using `Time-of-use_Price.csv`; rates in 1e-4 CNY/kWh: 3784, 9014, 12064.
* `energy_charge_fen = (energy_wh * rate + 50_000) // 100_000`  (round half up)
* `amount_fen = max(0, energy_charge_fen + 20 - discount_fen)`; 1 CLT smallest unit = 1 experimental fen.
* `crosses_rate_change = 1` marks sessions that run through a tariff change but are billed at the start-time rate.

## Re-run
```
python3 -I sample_stratified.py --source Charging_Data.csv --outdir out --n 1000 --sepolia 100 --seed 355
python3 -I tou_reference.py --source Charging_Data.csv --tou Time-of-use_Price.csv \
        --manifest out/sample_manifest.csv --out out/expected_bills.csv
```
Requires Python 3.10+, pandas, numpy. Do not edit `Charging_Data.csv`: its hash is part of the record commitment.
