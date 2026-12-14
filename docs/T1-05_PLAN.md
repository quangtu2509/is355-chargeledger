# T1-05: our bills vs the operator's recorded amounts on all eligible sessions (plan, written before any run)

Status: written 14/12/2026, **before** the runner exists and before any amount of the full dataset was compared.
Committed before the first run. Nothing in this file may change after the first run; any later change is a new row in
`results/DEVIATIONS.md`. Added after the report (lecturer's review of 13/12, Part I Sect. 7.1 and Part II "Đối chiếu với
số tiền gốc", RQ1 of the planned paper). It gets `DEVIATIONS.md` row 28. No registered result or verdict changes.

**What was seen before writing this plan:** the CSV header and its first two data rows (printed with `head -3`).
- Row 1: 6.24 kWh at 23:35 (off-peak, published 0.3784 CNY/kWh); electricity cost 2.60, service charge 3.74, gross 6.34, paid 6.34 CNY.
- Row 2: 0.62 kWh at 23:35; 0.26, 0.37, 0.63, 0.63 CNY.
- Hence implied electricity about 0.417 CNY/kWh, not 0.3784, and a service charge of about 0.60 CNY/kWh, not a fixed 0.20 CNY per session.
- These two rows shaped the expectations below; nothing else was looked at.

## Question
How far are the bills of our tariff model (`data_prep/tou_reference.py`: published time-of-use rates, start-time rule,
round half up; fixed experimental service fee 20 fen) from the amounts the operator recorded? Which of the two rules
(start-time tier, pro-rata by duration) is closer to what the operator charged for energy?

## Data
- `Charging_Data.csv`, SHA-256 checked against `data_prep/manifest.json`.
- Population: the 350,085 eligible rows (not flagged abnormal, energy > 0, paid ≥ 0; same rule and parsing as
  `sample_stratified.py` and `count_exclusions.py`).
- Whole population, not a sample, so no confidence intervals: every quantity is a census of the eligible rows.
- Operator fields, converted to integer fen (×100, exact for 2-decimal values):
  - `op_elec` = Electricity cost;
  - `op_serv` = Service charge;
  - `op_gross` = Transaction Amount;
  - `op_paid` = Actual Payment.
- Energy `E` in Wh = kWh × 1000.

## Quantities (computed by `experiments/run_t1_05.py`, functions of `tou_reference.py` and `tou_sensitivity.py` reused unchanged)
1. **Our energy charge** under both rules:
   - `elec_start` = `energy_charge_fen(E, rate at start minute)`;
   - `elec_pro` = `prorata_energy_charge_fen(E, start, end)`;
   - our gross = energy charge + 20 fen.
2. **Comparisons** (diff = operator − ours, fen):
   - (a) `op_elec` vs `elec_start`;
   - (b) `op_elec` vs `elec_pro`;
   - (c) `op_gross` vs our gross, start rule;
   - (d) `op_gross` vs our gross, pro-rata.
   - For each: share with diff = 0; share with |diff| ≤ 1 fen (rounding of 2-decimal kWh and CNY); share with |diff| > 1; median, p10, p90 of diff and of the relative difference (operator / ours − 1); total operator / total ours − 1.
   - Reported for all eligible rows, and split by crossing / non-crossing a tariff change, start tier, district and month.
3. **Internal consistency of the operator's record:**
   - `op_elec + op_serv = op_gross` (count of exact equality);
   - `op_paid` =, <, > `op_gross`.
4. **Implied rates**, only for E ≥ 1,000 Wh, so that 0.01 CNY rounding moves the rate by at most 1%:
   - `op_elec / E` in CNY/kWh: distribution (median, p10, p90, share within ±1% of the median) per published start tier, per month and per district;
   - `op_serv / E` in CNY/kWh: the same.
5. **Which rule, independent of the price level.**
   - On non-crossing sessions with E ≥ 1,000 Wh, where both rules give the same energy charge, estimate the scale `k = median(op_elec / elec_start)`.
   - On crossing sessions, compare `|op_elec − k·elec_start|` with `|op_elec − k·elec_pro|`.
   - Report the share closer to each rule, the ties, and the share within 1 fen of each scaled rule.
   - Sensitivity: `k` estimated per month instead of globally.
6. **Code-path check (pass criterion):** for the 1,100 sample sessions, `elec_start + 20` equals `amount_fen` of `data_prep/expected_bills.csv` in 1,100/1,100. If not, the cause is found before anything is reported.

## Expectations (from the two rows above; descriptive, not hypotheses)
- E1: `op_elec` rarely equals our `elec_start` (the operator's energy rate seems to be about 10% above the published rate).
- E2: `op_gross` almost never equals our gross (the operator charges a service fee per kWh, our model a fixed 20 fen).
- E3: `op_elec + op_serv = op_gross` in nearly all rows.
- E4: after scaling by `k`, one rule fits the crossing sessions clearly better than the other. Which one is not predicted.

None of these has a pass criterion; the only pass criterion is the code-path check (6). Whatever the outcome, it is
reported; the paper's claim "the bill equals an independent reference" stays a claim about internal consistency.

## Outputs (no per-session operator data enters the repository)
- `results/raw/T1-05_groups.csv`: one row per (month, district, start tier, crossing) cell, with counts and sums for every comparison and component.
- `results/raw/T1-05_diffs.csv`: histogram of diff in fen per comparison (value, count).
- `results/raw/T1-05_rates.csv`: implied-rate quantiles per tier, month and district.
- `results/raw/T1-05_rule.csv`: the rule identification, global and per month.
- Meta: `results/logs/T1-05_meta.json` (source hash, command, commit, run time).
- Tables from `scripts/aggregate_t1_05.py` in `make results`; manifest rows from R64; config `configs/T1-05.yaml`.
- Command: `make runs-t1-05 DATASET=<folder>` (pilot venv).
