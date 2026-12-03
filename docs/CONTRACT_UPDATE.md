# Contract update for Week 4 feedback items 1 and 2 (03/12/2026)

> **Status.** The numbers in "Measured results" below are the first pilot (`pilot/results_laptop_v2`).
> After it, `quote_payload` was added (pay gas +115 in every variant, `results/DEVIATIONS.md` row 3) and the
> registered runs T1-03, T2-01, T5-01 were made: use `results/tables/` and `docs/REPORT_H3_H4.md` for the
> report, not the pilot numbers here. Tests now: 124 passed (`results/logs/ape_test.log`).

## What the feedback asked
1. **[High] Baseline B is too weak**, so H3 is trivially true: B stores neither energy nor a settled flag.
   Add a strong baseline **B2** that stores energy and start time (2 slots) and a settled flag, but no hash,
   and measure what the hash adds and what it costs.
2. **[High] F stores redundant fields**: `record_hash` already commits to energy and start, so storing them
   again in plain costs about 2 x 22,100 gas. Add a hash-only variant **F2** and measure it in T2-01 and T5-01.
   H4 (+45-60% gas) depends on this storage choice.

## What changed
`ChargeLedger.vy` (identical copies in `ape_project/contracts/` and `pilot/contracts/`) gets a third immutable
switch. The constructor is now `(token, rates, service_fee, hash_check, one_time, store_plain)`.

| Switch | Effect |
|---|---|
| `HASH_CHECK` | stores `record_hash` at registration; `pay_session` recomputes SHA-256 over the full payload and compares |
| `ONE_TIME` | stores `settled`; a second payment reverts |
| `STORE_PLAIN` (new) | stores `energy_wh` and `start_minute`; `pay_session` and `quote` compare them with the payload |

Before this change, storing energy/start was tied to `HASH_CHECK`. The Week 4 variants keep their behaviour:

| Variant | (HASH_CHECK, ONE_TIME, STORE_PLAIN) | Role |
|---|---|---|
| B | (F, F, F) | weak baseline (Week 4) |
| H | (T, F, T) | hash without settled flag (Week 4) |
| G | (F, T, F) | settled flag only (Week 4) |
| F | (T, T, T) | ChargeLedger as specified in Week 4 |
| **B2** | (F, T, T) | strong baseline: plain energy/start and settled flag, no hash |
| **F2** | (T, T, F) | hash-only ChargeLedger |

In F2 `quote(ref, energy)` is only a calculator (it has no stored energy to compare with). The new view
`quote_payload(p)` runs every record check of `pay_session` except the caller (shared internal `_verify`), so a
payer can verify a record before paying in every variant.

Tests: `ape_project/tests/test_variants.py` (61 new tests) checks flags, which slots each variant writes, a valid
payment, duplicate settlement, and 6 tampered payload fields x 6 variants against a predicted outcome.
The pilot `pilot/pilot_anvil.py` now deploys 6 variants, adds P1b (all 1,100 sessions settled on B2 and F2),
uses fresh recipient accounts per variant in P2, and extends P3 to 16 cases per variant with a registered
prediction (`predicted_blocked`).

## Measured results
Raw files: `pilot/results_laptop_v2/` (`pilot_results.json`, `pilot_run.log`, `ape_test.log`, `env.txt`,
`pip_freeze_*.txt`, `pilot_time.txt`). Machine: i5-12500H, 7.6 GiB RAM for WSL2 Ubuntu 24.04, Anvil 1.5.1,
Vyper 0.4.3, Ape 0.8.54. Pilot wall time 11 min 51 s.

**Tests:** 75 passed (14 Week 4 + 61 new).
**Bill correctness:** P1 (F) 1,100/1,100 quotes equal the reference bill; P1b B2 1,100/1,100 and F2 1,100/1,100
sessions settled at exactly the reference bill (0 mismatches).

**Gas per session** (register median + pay median, recipient already holds tokens; n = 10 registrations,
8 existing-recipient payments per variant; one deployment per variant, so this is a pilot, not the M2 run):

| Variant | register | pay (existing) | per session | vs B | vs B2 |
|---|---:|---:|---:|---:|---:|
| B | 124,121 | 58,244 | 182,365 | 1.000 | 0.720 |
| H | 190,688 | 65,216 | 255,904 | 1.403 | 1.010 |
| G | 124,121 | 80,525 | 204,646 | 1.122 | 0.808 |
| F | 190,688 | 87,497 | 278,185 | 1.525 | 1.098 |
| **B2** | 168,471 | 84,938 | 253,409 | 1.390 | 1.000 |
| **F2** | 146,308 | 83,084 | 229,392 | 1.258 | **0.905** |

* F2 is 24,017 gas (9.5%) cheaper per session than B2.
* F2 is 48,793 gas cheaper than F: 44,380 at registration (2 fresh storage slots) and 4,413 at payment
  (2 storage reads and comparisons). This is the cost of the redundant fields named in item 2.
* Payment to a recipient with zero balance costs about 17,100 gas more in every variant (`pay_new_recipient_median`).
* Deployment: 1,215,951-1,215,987 gas per variant; runtime size 4,848 bytes for all.
* `approve_first` for B2/F2 (28,667) is lower only because P1b had already approved those contracts; it is not
  a property of the variant.

**Abuse matrix (P3):** 6 variants x 16 cases = 96 cells, **96/96 as predicted**. Cases blocked out of 16:
B 9, H 15, G 10, F 16, **B2 12**, **F2 16**.
B2 blocks duplicate settlement and tampered energy/start, but **accepts a payload with a changed post id,
historical gross amount, historical paid amount or schema tag** (A10-A13): the payment settles against a record
that differs from the registered one. Only the hash variants (H, F, F2) block these. The bill itself is unchanged
in A10-A13 because the rate is snapshotted at registration, so the hash adds record integrity, not bill accuracy.

## Effect on conclusions (for the report and `DEVIATIONS.md`)
* H3 should compare F2 with B2, not only with B: against B2, the hash-only design is **cheaper** (-9.5%) and
  blocks 4 more abuse types (16/16 vs 12/16).
* H4 ("+45-60% gas over B") holds for F (+52.5%) but depends on storage: F2 is +25.8% over B and -9.5% vs B2.
  Restate H4 as the cost of the hash relative to B2.
* Deviation from the Week 4 plan: two variants added (B2, F2), P1b added, P3 extended from 11 to 16 cases,
  recipients in P2 made fresh per variant. Week 4 results stay in `pilot/results/` and `pilot/results_laptop/`.
* Small change to old numbers: the third immutable adds 36 gas per call (B register 124,085 -> 124,121) and
  about 19,800 gas to deployment.

## Trade-off to state in the report
F2 does not store energy and start, so the contract cannot check that the `energy_wh`/`start_minute` arguments
the operator passes at registration (used for bounds checks and the rate tier) agree with what `record_hash`
commits to. F would catch such an operator mistake at payment time (the payment reverts). F2 relies on the
operator building the hash and the arguments from the same row; the payment still settles exactly the committed
energy.

## Re-run
```
cd ape_project && ape test --network ethereum:local:foundry                     # venv ~/venvs/ape
cd pilot && python3 -I pilot_anvil.py --anvil "$(which anvil)" --support ../data_prep --out results_<name>   # venv ~/venvs/pilot
```
