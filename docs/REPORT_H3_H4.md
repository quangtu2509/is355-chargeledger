# Report text for H3 and H4 after Week 4 feedback items 1-3 (draft for the Week 5 LNCS report)

Every number below comes from `results/tables/` (built by `python3 -I scripts/aggregate_h3_h4.py` from
`results/raw/`); the result ID (R#) points to `results/RESULTS_MANIFEST.csv`. Runs: 03/12/2026, Anvil 1.5.1,
Vyper 0.4.3, laptop i5-12500H / WSL2 Ubuntu 24.04. Changes to the plan: `results/DEVIATIONS.md` rows 2-7.

---

## Part 0 rows (Response to Week 4 feedback)

| # | Comment (priority) | What we changed | Evidence |
|---|---|---|---|
| 1 | [High] Baseline B is too weak, so H3 is trivially true; add the baseline a normal developer would write (energy, start, settled flag, no hash) and measure what the hash adds and costs | New strong baseline B2 = (no hash, one-time flag, plain energy and start) from the same source via a third switch STORE_PLAIN. T1-03 now runs 7 attack classes x 200 attempts on B, B2, F, F2; T2-01 runs a 16-case matrix on six variants | R1-R4; `results/raw/T1-03_attempts.csv`, `T2-01_matrix.csv`; `ape_project/tests/test_variants.py` |
| 2 | [High] F stores energy and start twice (they are inside recordHash, ~44k gas); let quote take the payload; measure a hash-only variant in T2-01 and T5-01; H4 depends on storage | New variant F2 = (hash, one-time flag, no plain fields). New view `quote_payload(p)` runs every record check of `pay_session`, so F2 can verify a record before payment. F2 measured in T2-01 (1,000 sessions) and T5-01 (3 state sizes). H4 is reported against B and B2 | R5-R10; `results/raw/T2-01_gas.csv`, `T5-01_gas.csv` |
| 3 | [Medium] Session takes 9 slots; packing must be done by hand; estimate the saving first | Estimate from the gas schedule written and committed first (`docs/PACKING.md`); `ChargeLedgerPacked.vy` (same interface, 63 tests) measured with the T2-01 procedure (T2-01P, exploratory): 28.9-47.6% less gas per session, within 0.75% of the estimate, bills and abuse matrix unchanged. The hash costs +24,746 gas per session in both layouts | R16-R20; `results/raw/T2-01P_gas.csv`; `results/DEVIATIONS.md` row 8 |

---

## Contract variants (replaces the first paragraph of Section 1.3)

One Vyper source gives six variants through three immutable switches: HASH_CHECK (store `record_hash` at
registration and recompute SHA-256 over the 8-word payload at payment), ONE_TIME (store a `settled` flag) and
STORE_PLAIN (store `energy_wh` and `start_minute` and compare them with the payload).

| Variant | HASH_CHECK | ONE_TIME | STORE_PLAIN | Role |
|---|:-:|:-:|:-:|---|
| B | - | - | - | weak baseline (manual-input flow of Akhter et al.) |
| H | x | - | x | ablation: hash without settled flag |
| G | - | x | - | ablation: settled flag only |
| F | x | x | x | ChargeLedger as specified in Week 4 |
| B2 | - | x | x | strong baseline: what a careful developer writes without a hash |
| F2 | x | x | - | hash-only ChargeLedger (proposed) |

The rate is copied into the session at registration in every variant, so the bill depends only on the
payload energy, the stored rate, the fee and the discount.

Constructor: `(token, rates[3], service_fee, hash_check, one_time, store_plain)`.
New row for Table A: `quote_payload(p: Payload)` - view, anyone - "unknown session"; "already settled" (flag);
"hash mismatch" (flag); "energy mismatch"/"start mismatch" (flag) - returns the bill - no gas as a call.
Updated measured values for Table A: deployment 1,293,351-1,293,387 gas (runtime 5,207 bytes, all variants);
register 124,116 (B) / 168,490 (B2) / 146,309 (F2) / 190,683 (F); pay to a known recipient 58,352 (B) /
85,046 (B2) / 83,186 (F2) / 87,599 (F); +17,102 for a recipient whose balance is zero (R5).

Step 2 "Improvement" line: replace "3 extra storage slots" by "F stores 3 slots more than B (hash, energy,
start); F2 stores 1 (hash); B2 stores 2 (energy, start)".

---

## H3 - what the hash adds (T1-03, T2-01)

**Registered H3.** B accepts >= 95% of duplicate and tampered payments; F accepts 0 of 200 in every class.

**Added after feedback 1 (not pre-registered, reported as such).** H3b: B2 already rejects every attack that
changes the amount paid; the hash adds protection only for fields that do not affect the bill.

**Result (R1, R2; n = 200 attempts per class and variant, 5,600 attempts in total).**

| Attack class (field changed) | Changes the bill? | B | B2 | F | F2 |
|---|---|---:|---:|---:|---:|
| duplicate payment | yes (second debit) | 200/200 | 0/200 | 0/200 | 0/200 |
| energy | yes | 200/200 | 0/200 | 0/200 | 0/200 |
| start minute | no (rate snapshotted) | 200/200 | 0/200 | 0/200 | 0/200 |
| post id | no | 200/200 | **200/200** | 0/200 | 0/200 |
| historical gross amount | no | 200/200 | **200/200** | 0/200 | 0/200 |
| historical paid amount | no | 200/200 | **200/200** | 0/200 | 0/200 |
| schema tag | no | 200/200 | **200/200** | 0/200 | 0/200 |

Accepted/200; 200/200 has an exact 95% interval of [98.2%, 100%], 0/200 of [0%, 1.8%] (two-sided
Clopper-Pearson; the registered one-sided bound for 0/200 is 1.5%). Every rejection carries the expected
reason: "already settled" (duplicates), "energy mismatch"/"start mismatch" (B2), "hash mismatch" (F, F2).
`quote_payload` rejected exactly the attempts that `pay_session` rejected (5,600/5,600). In B, the 200 accepted
energy changes moved the bill in 134 attempts (61 under-charged, 13,262 fen in total; 73 over-charged, 15,137
fen); in 66 the change (for example 1 Wh) did not change the rounded bill.

The six-variant matrix (R4; 16 cases, one deterministic run per cell) agrees with the prediction in 96/96
cells. Cases blocked out of 16: B 9, H 15, G 10, F 16, B2 12, F2 16. The nine cases that do not involve the
record (wrong payer, unknown session, duplicate registration, unauthorised registration, wrong quote, three
boundary inputs, no allowance) are blocked by every variant.

**Verdicts.**
* Registered H3: **supported** (B 200/200 in all 7 classes; F 0/200 in all 7 classes). As the feedback
  points out, this comparison is weak: B lacks both checks by construction.
* H3b (exploratory): **supported**. B2 blocks every bill-changing attack (duplicate, energy) and also the
  start-minute change; it accepts all four changes to fields outside the bill. The hash (F, F2) is what
  separates 12/16 from 16/16. What the hash buys over a careful baseline is therefore **record integrity of the
  fields the contract does not price** (station, historical amounts, schema version), not bill correctness.
  This matters for audit and dispute (the settled record must be the registered one); it does not change
  the amount paid in our tariff model.

---

## H4 - what the hash costs (T2-01, T5-01)

**Registered H4.** I2 adds 45-60% gas per session (register + pay) relative to B, 95% CI of the ratio inside
[1.45, 1.60]; gas does not depend on the number of stored sessions (spread <= 0.5%); medians within +-10% of
the Week 4 estimate.

**Result (R5-R10).** Gas per session = register + pay to a recipient that already holds tokens; T2-01:
1,000 stratified sessions per variant, 990 paired sessions (the same session in every variant; the first
payment to each of the 10 stations is reported separately as a first write). 1,000/1,000 bills equal the
reference in every variant.

| Variant | register (mean) | pay, known recipient (mean) | per session (mean) | vs B | vs B2 |
|---|---:|---:|---:|---:|---:|
| B | 124,116 | 58,352 | 182,469 | 1.000 | 0.720 |
| G | 124,116 | 80,633 | 204,750 | 1.122 | 0.808 |
| H | 190,683 | 65,318 | 256,002 | 1.403 | 1.010 |
| B2 | 168,490 | 85,046 | 253,537 | 1.389 | 1.000 |
| **F2** | 146,309 | 83,186 | 229,496 | 1.258 | **0.905** |
| F | 190,683 | 87,599 | 278,283 | 1.525 | 1.098 |

Gas for the same input is deterministic. Within a variant the per-session SD is 44 gas (from calldata bytes of
different energies and start minutes); between variants the paired difference is identical in all 990
sessions (for example F2 - B2 = -24,041 gas in 990/990 sessions), so the 95% CI of every ratio collapses to its
value (range of F/B over 990 sessions: 1.5249-1.5255). We report the range instead of a degenerate CI.

T5-01 (720 calls, R9-R10): for B and F every configuration mean is within +0.48% to +1.31% of the Week 4
estimate; the mean changes by at most 0.059% between 0, 100 and 1,000 stored sessions.

**Where the gas goes (paired differences, R6):**
* F - F2 = +48,787 per session: +44,374 at registration (two new storage slots, 2 x 22,100 = 44,200) and +4,413
  at payment (two cold reads, 2 x 2,100, plus two comparisons). This is the redundancy named in feedback 2.
* F2 - B2 = -24,041: registration writes one slot (hash) instead of two (energy, start): -22,181; payment
  reads one slot instead of two but adds SHA-256 over 256 bytes and the ABI encoding: -1,860.
* F - B2 = +24,746: the hash slot (+22,193 at registration) and its read and SHA-256 (+2,553 at payment).
* G - B = +22,281 per session: the settled flag (one new slot at payment).

**Verdicts.**
* Registered H4: **supported** for the variant registered in Week 4: F/B = 1.525 (inside [1.45, 1.60]), state
  spread 0.059% (<= 0.5%), estimates within 1.31%.
* The feedback is confirmed: the 45-60% figure is a property of the storage layout, not of I2. The hash-only
  layout F2 costs +25.8% over B (outside [1.45, 1.60]) and **-9.5% relative to the strong baseline B2**.
  Restated H4 for the final report: "Relative to a baseline that stores energy, start and a settled flag (B2),
  the hash-only design F2 changes gas per session by -9.5% (-24,041 gas), and the Week 4 layout F by +9.8%
  (+24,746 gas)." No practical-significance threshold was registered for the B2 comparison.
* **The sign of F2 vs B2 depends on the layout (feedback item 3, T2-01P, below).** With the session packed by
  hand, energy and start fit in spare bits, so B2 no longer pays for two slots and F2/B2 = 1.185 (+24,617).
  The layout-independent result is the absolute cost of I2a: **F - B2 = +24,746 gas per session in both
  layouts** (one 256-bit slot, its read and one SHA-256 over the payload). Report this number, not a ratio.

---

## H4 and the storage layout: packed session (feedback item 3, T2-01P, exploratory)

Vyper gives every struct member its own slot, so `Session` used 9 slots. `ChargeLedgerPacked.vy` packs payer,
rate, energy, start and the settled bit into one word and recipient, fee and discount into a second (hash in
a third slot when HASH_CHECK is on); same interface and switches. The saving was estimated from the gas
schedule and committed **before** the run (`docs/PACKING.md`, commit 1b896f1); the T2-01 procedure was then
run unchanged on the packed contract (1,000 sessions x 6 variants; R16-R19).

| Variant | Unpacked | Packed | Saving | Packed vs estimate |
|---|---:|---:|---:|---:|
| B | 182,469 | 129,687 | -28.9% | -0.29% |
| G | 204,750 | 132,708 | -35.2% | -0.41% |
| H | 256,002 | 154,562 | -39.6% | -0.54% |
| B2 | 253,537 | 132,837 | -47.6% | -0.75% |
| F2 | 229,496 | 157,454 | -31.4% | -0.34% |
| F | 278,283 | 157,583 | -43.4% | -0.63% |

Bills (1,000/1,000 per variant) and the abuse matrix (96/96, same revert reasons) are unchanged. Packed, F/B =
1.215 (outside the registered [1.45, 1.60]) and F2/B2 = 1.185. Costs of packing: two range checks (service
fee and discount below 2^48 fen), +99,638 gas at deployment, runtime 5,666 bytes. Not measured on the packed
layout: T5-01 (state size) and Sepolia.

---

## Trade-off to state (threats and design discussion)

* **F2 trusts the operator to make the registration arguments match the hash.** F2 does not store energy and
  start, so the contract cannot check that the `energy_wh`/`start_minute` passed to `register_session` (used
  for the bounds check and the tariff tier) equal the values inside `record_hash`. F would reject the payment
  if they differ. In F2 the payment still settles exactly the committed energy at the registered rate. This
  is the same trust assumption as T4-06 (the operator can commit false data in every variant); a full fix is
  to pass the payload at registration and hash it on-chain (extra calldata plus one SHA-256; not measured),
  which we leave as future work.
* **Hash protection of non-billed fields only matters if someone reads them.** In our model the post id and
  the historical amounts do not enter the bill; the value of the hash is that the settled record is provably
  the registered one (dashboard, audit against the CSV). Where only the amount matters, B2 is sufficient.
* **quote(ref, energy)** in F2 and G is a calculator (no stored energy to compare). Clients should call
  `quote_payload`, which agrees with `pay_session` in 5,600/5,600 T1-03 attempts.

---

## Table 5 rows to replace (Expected vs observed, Week 5 Part 3b)

| Hyp. | Expected (Week 4) | Observed (n, interval) | Criterion | Verdict | Explanation |
|---|---|---|---|---|---|
| H3 | B accepts >= 190/200 per class; F 0/200 | B 200/200 in 7 classes [98.2, 100]%; F 0/200 in 7 classes [0, 1.8]% (n = 200 each) | F accepts 0; B rejects <= 5% | Supported | Trivial against B (feedback 1); see H3b |
| H3b (added 03/12, exploratory) | - | B2 0/200 duplicate/energy/start, 200/200 post id, hist. gross, hist. paid, schema tag; F2 0/200 in all 7 | - | Supported | Hash adds integrity of non-billed fields only |
| H4 | F/B 1.45-1.60; state spread <= 0.5%; medians within +-10% | F/B 1.525 (990 paired sessions, range 1.5249-1.5255); spread 0.059%; +0.48% to +1.31% vs estimate | ratio inside [1.45, 1.60] | Supported | Holds for the unpacked layout F only (F2/B 1.258; packed F/B 1.215); the hash costs +24,746 gas per session in every layout |
