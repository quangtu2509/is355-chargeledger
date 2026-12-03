# Regenerate every H3/H4 table and figure from results/raw with one command:  make results   (venv ~/venvs/results)
# Raw files come from experiments/run_h3_h4.py (venv ~/venvs/pilot); see results/RESULTS_MANIFEST.csv.
PY ?= python3 -I
ANVIL ?= $(shell which anvil)
COMMIT ?= $(shell git rev-parse --short HEAD)

results:
	$(PY) scripts/aggregate_h3_h4.py
	$(PY) scripts/aggregate_packing.py
	$(PY) scripts/make_figures_h3_h4.py

# Re-run the registered scenarios (about 10 min in parallel; overwrites results/raw for these scenarios)
runs:
	cd experiments && \
	( $(PY) run_h3_h4.py --scenario T1-03 --port 8571 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T1-03_run.log & \
	  $(PY) run_h3_h4.py --scenario T2-01 --port 8572 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T2-01_run.log & \
	  $(PY) run_h3_h4.py --scenario T5-01 --port 8573 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T5-01_run.log & \
	  wait )

# Exploratory packed layout (feedback item 3; about 16 min)
runs-packing:
	cd experiments && $(PY) run_packing.py --port 8574 --anvil "$(ANVIL)" --support ../data_prep --out ../results --commit "$(COMMIT)" > ../results/logs/T2-01P_run.log

.PHONY: results runs runs-packing
