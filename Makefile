# Regenerate every H3/H4 table and figure from results/raw with one command:  make results   (venv ~/venvs/results)
SHELL := /bin/bash
.SHELLFLAGS := -o pipefail -c    # a failing run is not hidden by | tee
# Raw files come from experiments/run_h3_h4.py (venv ~/venvs/pilot); see results/RESULTS_MANIFEST.csv.
PY ?= python3 -I
ANVIL ?= $(shell which anvil)
COMMIT ?= $(shell git rev-parse --short HEAD)

DATASET ?= ../Dataset

results:
	$(PY) scripts/aggregate_h3_h4.py
	$(PY) scripts/aggregate_packing.py
	$(PY) scripts/aggregate_correctness.py
	$(PY) scripts/aggregate_sepolia.py
	$(PY) scripts/aggregate_amsterdam.py
	$(PY) scripts/aggregate_t4_06q.py
	$(PY) scripts/aggregate_fees.py
	$(PY) scripts/aggregate_f3.py
	$(PY) scripts/aggregate_t1_05.py
	$(PY) scripts/make_figures_h3_h4.py
	$(PY) scripts/make_figures_correctness.py

# T1-01 (H1) on Anvil, pilot venv (about 8 min); overwrites results/raw/T1-01_bills.csv
runs-t1-01:
	cd experiments && $(PY) run_t1_01.py --port 8575 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T1-01_run.log

# T1-02 (data check C1) and T2-02 (H6), Python only, pilot venv (about 15 s); needs Charging_Data.csv and
# Time-of-use_Price.csv in $(DATASET) (not in the repository; the SHA-256 is checked against data_prep/manifest.json)
runs-data-checks:
	cd experiments && $(PY) run_data_checks.py --source "$(abspath $(DATASET))/Charging_Data.csv" --tou "$(abspath $(DATASET))/Time-of-use_Price.csv" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T1-02_T2-02_run.log

# T1-05 (DEVIATIONS row 28, plan docs/T1-05_PLAN.md): our bills vs the operator's recorded amounts on all 350,085
# eligible sessions, Python only, pilot venv; needs the dataset in $(DATASET); raw files hold aggregates only
runs-t1-05:
	cd experiments && $(PY) run_t1_05.py --source "$(abspath $(DATASET))/Charging_Data.csv" --tou "$(abspath $(DATASET))/Time-of-use_Price.csv" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T1-05_run.log

# T4-07 (detect only): altered copies of Charging_Data.csv must stop run_data_checks.py at the hash gate (pilot venv)
runs-t4-07:
	cd experiments && $(PY) run_t4_07.py --source "$(abspath $(DATASET))/Charging_Data.csv" --tou "$(abspath $(DATASET))/Time-of-use_Price.csv" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T4-07_run.log

# T4-06Q (added after M2; plan docs/T4-06Q_PLAN.md fixed before any run): operator commits false data, quantified;
# Anvil 1.5.1, pilot venv, about 20 s
runs-t4-06q:
	cd experiments && $(PY) run_t4_06q.py --port 8577 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T4-06Q_run.log

# T7-01 (H1) on Anvil, pilot venv (about 3 min): 3 tariff vectors x (1,000 strat + 56 boundary + 200 random cases)
runs-t7-01:
	cd experiments && $(PY) run_t7_01.py --port 8576 --anvil "$(ANVIL)" --support ../data_prep --tou "$(abspath $(DATASET))/Time-of-use_Price.csv" --out ../results --commit "$(COMMIT)" > ../results/logs/T7-01_run.log

# T6-01 (H1) end to end on Anvil, 3 fresh runs (about 5 min), pilot venv; needs the dataset for Step 1
runs-t6-01:
	cd experiments && $(PY) run_t6_01.py --port 8580 --anvil "$(ANVIL)" --source "$(abspath $(DATASET))/Charging_Data.csv" --tou "$(abspath $(DATASET))/Time-of-use_Price.csv" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T6-01_run.log

# T5-02 / T6-02 (H5) on Sepolia, pilot venv. Needs SEPOLIA_RPC_URL and CL_PASSPHRASE in the environment and the
# keystore ~/.ape/accounts/chargeledger.json (ape accounts generate chargeledger); nothing secret is written.
# Order: sepolia-anvil-ref (once) -> sepolia-deploy -> sepolia-window W=A -> (another day/time) W=B -> sepolia-readback
SEP = cd experiments && $(PY) run_sepolia.py --support ../data_prep --out ../results --commit "$(COMMIT)"
sepolia-anvil-ref:
	$(SEP) all --network anvil --anvil "$(ANVIL)" > ../results/logs/T5-02_anvil_run.log
sepolia-deploy:
	$(SEP) deploy --network sepolia --rpc-name alchemy 2>&1 | tee -a ../results/logs/T5-02_sepolia_run.log
sepolia-window:
	$(SEP) window --window $(W) --network sepolia --rpc-name alchemy 2>&1 | tee -a ../results/logs/T5-02_sepolia_run.log
sepolia-resume:                # finish window W: what is settled on chain is skipped (DEVIATIONS row 17)
	$(SEP) window --window $(W) --only-missing --network sepolia --rpc-name alchemy 2>&1 | tee -a ../results/logs/T5-02_sepolia_run.log
sepolia-readback:
	$(SEP) readback --network sepolia --rpc-name alchemy $(if $(PAGE),--page $(PAGE)) 2>&1 | tee -a ../results/logs/T5-02_sepolia_run.log

# T3/T4 functional and security tests, ape venv; JUnit XML is the raw file
runs-tests:
	cd ape_project && ape test --network ethereum:local:foundry --junitxml=../results/raw/T3_T4_tests.xml -o junit_suite_name=T3_T4 > ../results/logs/ape_test_t3_t4.log

# Re-run the registered scenarios (about 10 min in parallel; overwrites results/raw for these scenarios)
runs:
	cd experiments && \
	( $(PY) run_h3_h4.py --scenario T1-03 --port 8571 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T1-03_run.log & \
	  $(PY) run_h3_h4.py --scenario T2-01 --port 8572 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T2-01_run.log & \
	  $(PY) run_h3_h4.py --scenario T5-01 --port 8573 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T5-01_run.log & \
	  wait )

# Supplementary (DEVIATIONS row 20): the gas runs again under the Amsterdam gas schedule that Sepolia runs, with
# anvil 1.10.1 installed apart from the registered anvil 1.5.1. Files get the suffix _amsterdam; nothing registered
# is overwritten. About 20 min in parallel.
ANVIL_AMS ?= $(HOME)/foundry-v1.10.1/bin/anvil
runs-amsterdam:
	cd experiments && 	( $(PY) run_h3_h4.py --scenario T2-01 --hardfork amsterdam --port 8581 --anvil "$(ANVIL_AMS)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T2-01_amsterdam_run.log & 	  $(PY) run_h3_h4.py --scenario T5-01 --hardfork amsterdam --port 8582 --anvil "$(ANVIL_AMS)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T5-01_amsterdam_run.log & 	  $(PY) run_packing.py --hardfork amsterdam --port 8583 --anvil "$(ANVIL_AMS)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T2-01P_amsterdam_run.log & 	  $(PY) run_sepolia.py all --network anvil --hardfork amsterdam --port 8584 --anvil "$(ANVIL_AMS)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T5-02_anvil_amsterdam_run.log & 	  wait )

# F3 (DEVIATIONS row 27, plan docs/F3_PLAN.md): the F2 gap closed by hashing the record at registration.
# Anvil 1.5.1 for the three scenarios, plus the T2-01F3 gas under Amsterdam (anvil 1.10.1). Pilot venv, new file names.
runs-f3:
	cd experiments && \
	( $(PY) run_f3.py --scenario T1-04 --port 8590 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T1-04_run.log & \
	  $(PY) run_f3.py --scenario T1-03F3 --port 8591 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T1-03F3_run.log & \
	  $(PY) run_f3.py --scenario T2-01F3 --port 8592 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T2-01F3_run.log & \
	  $(PY) run_f3.py --scenario T2-01F3 --hardfork amsterdam --port 8593 --anvil "$(ANVIL_AMS)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T2-01F3_amsterdam_run.log & \
	  wait )

# Exploratory packed layout (feedback item 3; about 16 min)
runs-packing:
	cd experiments && $(PY) run_packing.py --port 8574 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T2-01P_run.log

# DApp (dapp/README.md): demonstration front end for ChargeLedgerF3; writes nothing to results/
dapp-data:       # pilot venv: ABIs + dapp/sessions.json from data_prep (after a contract change)
	$(PY) dapp/build_dapp_data.py
dapp-anvil:      # pilot venv, anvil running on 127.0.0.1:8545: deploy token + F3, write dapp/deployment.anvil.json
	$(PY) dapp/deploy_dapp.py --network anvil
dapp-serve:      # open http://localhost:8000/?net=anvil (or ?net=sepolia)
	python3 -m http.server 8000 --directory dapp

.PHONY: dapp-data dapp-anvil dapp-serve results runs runs-f3 runs-t1-05 runs-amsterdam runs-t4-06q runs-packing runs-t1-01 runs-data-checks runs-t4-07 runs-t7-01 runs-t6-01 runs-tests sepolia-anvil-ref sepolia-deploy sepolia-window sepolia-resume sepolia-readback
