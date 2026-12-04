# T4-06Q: operator commits false data, quantified (plan, written before any run)

Status: **approved by the group on 04/12/2026**. Committed to the repository **before** the runner exists and before any run, like
`docs/PACKING.md`. Nothing in this file may change after the first run; any later change is a new row in
`results/DEVIATIONS.md`.

## Why
The course note "Kịch bản bảo mật đủ khó" asks every group for at least one scenario at the edge of the design
with a **quantitative** result and a **pass criterion**, not only a recorded limitation. T4-06 (Week 4 plan, one
run) shows only that a falsified registration is paid. T4-06Q measures **how much** money such a falsification
moves and **which off-chain check detects it**. It is added after M2 (tag `m2-freeze`, commit 9f8fd3c); the
contract is not changed. It gets `DEVIATIONS.md` row 22 and manifest row R52 (row 21 / R51 are reserved for T1-01X).

## Threat
The operator (or a leaked operator key) registers a session whose payload differs from the source record, with a
`recordHash` that matches the **false** payload. The payer pays the false bill (collusion when the bill is lower;
an unchecking payer when it is higher). The contract cannot detect this: the hash proves that the record did not
change after commitment, not that it is true.

## Setup
- Environment: registered Anvil 1.5.1 (default hard fork), variant **F**, fresh chain, the T2-01 helpers of
  `experiments/run_h3_h4.py` (same payload, hash and payment code).
- Sessions: from the 1,000 stratified sessions, draw with `numpy.random.default_rng(7008)` 200 sessions for the
  falsified group and 200 different sessions for an honest control group.
- Five falsification classes, 40 sessions each (assignment by the same rng; for class 5 only sessions whose true
  start is not in an off-peak period are eligible):

  | Class | Field changed in the registered payload | Value |
  |---|---|---|
  | E50 | energy | `E' = E // 2` |
  | E10 | energy | `E' = E * 9 // 10` |
  | E+10 | energy | `E' = E * 11 // 10` (bounded by 1,000,000 Wh) |
  | E1 | energy | `E' = E - 1` |
  | S | start minute | 180 (03:00, off-peak) |

- Each falsified session: operator registers the false payload and its hash; payer pays the bill of the false
  payload. Control sessions: true payload, true bill.
- One extra session measures the upper bound of a single falsified registration: `E' = 1,000,000` Wh (the
  contract cap) at start minute 1,140 (sharp).

## Measurements
1. Accepted payments (status 1) per class.
2. Impact per session = settled amount − reference bill of the **true** record (fen; negative = station loses,
   positive = payer over-charged); sum and median per class.
3. **Audit A (amount check, as in T6-01):** compare each `SessionSettled.amount` with `expected_bills.csv`.
4. **Audit B (record check, Step 7 "verify record"):** recompute `sha256(abi.encode(P))` from the manifest row
   (true record) and compare with the on-chain `sessions(ref).record_hash`.
5. Gas of the falsified register and pay calls (for completeness only).

## Expected results and pass criteria (fixed now)
| # | Quantity | Expected | Pass criterion |
|---|---|---|---|
| P1 | Falsified payments accepted by the contract | 200/200 (outside the design) | none (recorded limitation) |
| P2 | Measured impact = impact predicted by the reference formula `amount(E', r') − amount(E, r)` | 200/200 | 200/200 equal, else bug |
| P3 | Audit B detects falsified sessions | 200/200 | 200/200 detected (one-sided 95% upper bound on the miss rate 1.5%) **and** 0/200 false alarms on controls |
| P4 | Audit A detects falsified sessions | the sessions whose bill changes; the number per class is computed from the formula **before** the run and written in the run log first | reported, no pass criterion; shows what an amount-only audit misses (expected: most of class E1) |
| P5 | Largest bill of one falsified registration | 1,000,000 Wh at 12,064 → 120,640 + 20 = 120,660 fen (1,206.60 CLT), measured once | measured = 120,660 |

If P2 or P3 fails, the cause is found and reported; the criterion is not changed.

## Outputs
- Runner: `experiments/run_t4_06q.py`; `make` target `t4-06q`.
- Raw: `results/raw/T4-06Q_sessions.csv` (one row per session: class, true and false fields, bills, impact,
  audit A, audit B, gas, status). Log and meta: `results/logs/T4-06Q_run.log`, `T4-06Q_meta.json`.
- Table: `results/tables/Tab_T4-06Q.csv/.tex` (per class: n, accepted, impact sum / median, audit A, audit B)
  built by `make results`.
- Paper: one or two sentences in Sect. 5.6, with P3 as the pass criterion and the impact numbers.
