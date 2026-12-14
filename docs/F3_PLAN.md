# F3: closing the F2 gap by hashing the record at registration (plan, written before any run)

Status: written 14/12/2026 after the lecturer's review of the Week 5 report, **before** the runner exists and before
any measurement; committed together with the contract and its tests. Nothing in this file may change after the
first run; any later change is a new row in `results/DEVIATIONS.md`. Added after M2 and after the report: it gets
`DEVIATIONS.md` row 27. No registered result, criterion or verdict is changed; `ChargeLedger.vy` is not touched.

## The gap
In F2 (hash + one-time flag, no plain fields) the operator calls
`register_session(ref, record_hash, energy_wh, start_minute, payer, recipient, discount)`. `energy_wh` and
`start_minute` are range-checked, `start_minute` selects the tariff tier whose rate is snapshotted, and
`energy_wh` is written to the `SessionRegistered` event, but nothing checks that they equal the values inside
`record_hash`. At payment F2 checks only the hash. So an operator (or a leaked operator key) can register the
**true** record hash with a start minute in another tier, and the payer who pays the true record is charged at the
wrong rate. F and B2 store the plain fields and reject such a payment; the report (Sect. 6.3) stated the gap but
did not measure it.

## Fix: variant F3 (`ChargeLedgerF3.vy`, both contract folders, identical)
`register_session(p: Payload, payer, recipient, discount)`: the operator submits the record itself. The contract
computes `ref = keccak256(abi_encode(p.source_file_hash, p.source_row))` and
`record_hash = sha256(abi_encode(<8 fields>))` on chain, range-checks `p.energy_wh` and `p.start_minute`, takes
the rate from `_tier(p.start_minute)` and stores what F2 stores (hash, payer, recipient, rate, fee, discount,
flag). `pay_session`, `quote_payload` and `quote` are those of F2. The check order of `register_session` is that of
`ChargeLedger.vy`. Ape tests: `ape_project/tests/test_f3.py` (33 tests, all pass before any run).

What F3 does **not** change: the operator is still trusted to submit the true record (T4-06Q). If the operator
submits a record with another start minute, the hash now commits that false value, so the payer who holds the
true record gets `hash mismatch`, and an audit against the source detects it (audit B of T4-06Q).

## Runs (all on fresh Anvil chains, seeds fixed here)
Runner `experiments/run_f3.py` (pilot venv). It reuses the functions of `experiments/run_h3_h4.py` unchanged.
For F3 a thin adapter translates the registered call `register_session(ref, rec, E, S, payer, recipient, d)` into
`register_session(P', payer, recipient, d)`, where `P'` is the record whose hash is `rec` with energy `E` and
start `S`; in every registered call except the three out-of-range cases A8 of the abuse matrix, `E` and `S` equal
the record's own values, so `P' = P`. In A8 the out-of-range value is inside the submitted record, which is the
only way F3 can receive it.

| ID | What | Variants | n | Environment |
|---|---|---|---|---|
| T1-03F3 | the T1-03 attack matrix (7 classes, seeds 7001-7007, same sessions and mutations) | F3 | 7 x 200 | Anvil 1.5.1 |
| T2-01F3 | the T2-01 procedure (16-case abuse matrix + 1,000 stratified sessions, same order) | F2 (control), F3 | 2 x 1,000 | Anvil 1.5.1; supplementary: Anvil 1.10.1 `--hardfork amsterdam` |
| T1-04 | register inputs that differ from the hashed record (new) | B2, F, F2, F3 | 2 classes x 200 | Anvil 1.5.1 |

T1-04 classes, each with `random.Random(seed)`, 200 sessions drawn with `rng.sample` from the 1,100 sessions of
`sample_manifest.csv` (as T1-03):
- `reg_start` (seed 7009): the operator registers start `S'`, drawn uniformly from the minutes whose tier rate
  differs from the rate of the true start `S`; energy unchanged.
- `reg_energy` (seed 7010): the operator registers energy `E'` drawn by the T1-03 energy mutator; start unchanged.

In B2, F and F2 the operator passes the true record hash with `S'` or `E'`; in F3 it submits the record with `S'`
or `E'`. Then the payer pays the **true** record with the amount returned by `quote_payload` (the honest bill if
`quote_payload` reverts). Measured per attempt: accepted, revert reason, payer debit, the registered rate, the
energy in `SessionRegistered`, and the impact `debit - bill of the true record`.

## Predictions and pass criteria (fixed now)
| # | Quantity | Expected | Pass criterion |
|---|---|---|---|
| P1 | T1-03F3: accepted attempts per class | 0/200 in each of 7 classes; duplicate -> `already settled`, the 6 field changes -> `hash mismatch` | 0/200 per class (exact 95% upper bound 1.8%) with the expected reason |
| P2 | T2-01F3: abuse matrix of F3 | 16/16 blocked, as predicted for F2 | 16/16 |
| P3 | T2-01F3: bills of F3 | 1,000/1,000 equal to the reference bill (a payment of the true record succeeds only if the on-chain hash equals the off-chain one) | 1,000/1,000 |
| P4 | T1-04 on F3 | 0/200 accepted in both classes, reason `hash mismatch` | 0/200 per class (one-sided 95% upper bound 1.49%) |
| P5 | T1-04 on F and B2 | 0/200 accepted; `start mismatch` / `energy mismatch` | 0/200 per class |
| P6 | T1-04 on F2 (the gap, measured) | `reg_start`: 200/200 accepted, debit = `amount(E, rate(S'))` in 200/200; the number of bills that differ from the true bill, and how many are lower or higher, is computed from the formula and written to the run log before the first transaction. `reg_energy`: 200/200 accepted at the true bill, but the `SessionRegistered` energy differs from the record in 200/200 | debit = predicted amount in 200/200, else a bug |
| P7 | T2-01F3: F2 control | gas of every F2 call equals `results/raw/T2-01_gas.csv` (same code, same order), 2,000/2,000 rows | 2,000/2,000; otherwise the F3 comparison is made only against this run's F2 and the difference is reported |
| G1 | register gas, F3 - F2, per session | about +1,000 gas (expected between 0 and +3,000): 4 more calldata words (+~400), keccak256 of 64 bytes and the SHA-256 precompile (60 + 12 x 8 = 156 gas plus call and memory) | descriptive; reported with the measured value whatever it is |
| G2 | pay gas, F3 - F2 | within +-200 gas (same checks; F3 has no immutable switches) | descriptive |
| G3 | session gas, F3 vs B2 | F3 stays cheaper than B2 (F2 - B2 = -24,041) | descriptive; if F3 >= B2 the Discussion statement "replacing the plain fields with the hash saves gas" is revised |

Every number goes into the raw files under new names (`T1-03F3_attempts.csv`, `T2-01F3_gas.csv`,
`T2-01F3_matrix.csv`, `T1-04_attempts.csv`, `*_amsterdam.csv`); no registered raw file is overwritten. Tables come
from `scripts/aggregate_f3.py` in `make results`; manifest rows R57 onwards; config `configs/F3.yaml`.
Trial runs of the committed code go to a scratch folder and are discarded.
