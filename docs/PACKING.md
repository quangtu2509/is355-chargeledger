# Packing the Session struct (Week 4 feedback item 3)

> **Feedback [Medium].** `Session` has 9 fields, so it takes 9 storage slots. The fallback "pack the struct"
> means packing bits by hand (for example energy, start, rate, fee and discount in one uint256); estimate the
> saving first.

Vyper 0.4.3 gives every struct member its own 32-byte slot, so packing has to be done by hand with shifts
and masks. This file first fixes the layout and a written estimate (Part A, written 03/12/2026 **before**
any packed contract was deployed), then reports the measurement (Part B). The packed contract is an
exploratory variant: it does not replace `ChargeLedger.vy`, and the registered runs (T1-03, T2-01, T5-01) are
not changed by it.

## A. Layout and estimate (fixed before measuring)

### A.1 Layout

Value ranges are already enforced by the contract or are added as new checks:

| Field | Bits | Range | Where enforced |
|---|---:|---|---|
| payer, recipient | 160 each | address | type |
| rate | 17 | <= 100,000 (MAX_RATE) < 2^17 | constructor / `set_tariff` (existing) |
| energy_wh | 20 | <= 1,000,000 (MAX_WH) < 2^20 | `register_session` (existing) |
| start_minute | 11 | < 1,440 < 2^11 | `register_session` (existing) |
| settled | 1 | bool | - |
| service_fee | 48 | < 2^48 fen | **new check** in constructor / `set_tariff` |
| discount | 48 | < 2^48 fen | **new check** in `register_session` |
| record_hash | 256 | bytes32 | needs its own slot |

```
word1 = payer | rate << 160 | energy_wh << 177 | start_minute << 197 | settled << 208     (209 of 256 bits)
word2 = recipient | service_fee << 160 | discount << 208                                  (256 of 256 bits)
record_hash                                                                               (own slot, HASH_CHECK only)
```

Each word is built in memory and written with one SSTORE. Energy and start are only filled in when
STORE_PLAIN is on, as in the unpacked contract, so the three switches keep their meaning.

| Variant | Slots written at registration, unpacked | Packed |
|---|---|---|
| B, G | payer, recipient, rate, fee (+ discount rewritten with 0) | word1, word2 |
| B2 | + energy, start | word1, word2 (energy and start fit in word1) |
| F2 | + hash | word1, word2, hash |
| H, F | + hash, energy, start | word1, word2, hash |

### A.2 Estimate

Gas schedule as in the Week 4 report (Section "Gas reasoning"): 22,100 for a new non-zero slot, 2,200 for
writing zero to an untouched slot, 2,100 cold read vs 100 warm read, 20,000 to set a zero slot that is already
warm, 2,900 to change a non-zero warm slot. Shifts and masks are a few hundred gas per call and are ignored.

**register_session.** Packed writes two words instead of 4 (B, G), 6 (B2), 5 (F2) or 7 (H, F) slots, and
the discount slot is no longer written separately.

* B, G, F2: 2 fewer new slots + discount = 2 x 22,100 + 2,200 = **-46,400**
* B2, H, F: 4 fewer new slots + discount = 4 x 22,100 + 2,200 = **-90,600**

**pay_session** (recipient already holds tokens). Every cold read of a session field after the first in a
word becomes a warm read (-2,000 each); setting `settled` changes a non-zero warm word (2,900) instead of
setting a fresh slot (20,000), -17,100.

| Variant | Cold session reads unpacked -> packed | Settled write | Estimate |
|---|---|---|---:|
| B | 5 -> 2 | - | -6,000 |
| G | 6 -> 2 | -17,100 | -25,100 |
| H | 8 -> 3 | - | -10,000 |
| B2 | 8 -> 2 | -17,100 | -29,100 |
| F2 | 7 -> 3 | -17,100 | -25,100 |
| F | 9 -> 3 | -17,100 | -29,100 |

**Per session** (register + pay; measured unpacked value from `results/tables/Tab_T2-01_gas.csv` minus the
estimated saving):

| Variant | Unpacked (measured, T2-01) | Estimated saving | Estimated packed | Estimated packed / B packed |
|---|---:|---:|---:|---:|
| B | 182,469 | -52,400 | 130,069 | 1.000 |
| G | 204,750 | -71,500 | 133,250 | 1.024 |
| H | 256,002 | -100,600 | 155,402 | 1.195 |
| B2 | 253,537 | -119,700 | 133,837 | 1.029 |
| F2 | 229,496 | -71,500 | 157,996 | 1.215 |
| F | 278,283 | -119,700 | 158,583 | 1.219 |

**What the estimate predicts.**

1. Packing saves about 29-47% per session in every variant.
2. Once packed, energy and start fit in spare bits of word1, so B2 costs about the same as B, and F about the
   same as F2. The redundant-storage argument of feedback item 2 disappears.
3. The record hash needs a full 256-bit slot of its own, so in the packed layout the hash is a **cost** over
   the strong baseline: F2/B2 is about **1.18** (+24,000), while unpacked F2/B2 = 0.905. The conclusion of
   item 2 ("the hash is not a cost over a careful baseline") holds only for the unpacked layout.

## B. Measurement (T2-01P, 03/12/2026)

**Setup.** `experiments/run_packing.py` runs the T2-01 procedure of `run_h3_h4.py` unchanged on
`ChargeLedgerPacked.vy`: same 1,000 stratified sessions in the same order, same payers and stations, same
16-case abuse matrix, each variant with its own token. Code commit **49279f5** (written in every raw row);
Anvil 1.5.1, Vyper 0.4.3, same laptop as T2-01; wall time 9 min 12 s. Raw: `results/raw/T2-01P_gas.csv`
(12,000 calls), `T2-01P_matrix.csv` (96 cells). Tables: `results/tables/Tab_T2-01P_*.csv`
(`python3 -I scripts/aggregate_packing.py`). Figure: `results/figures/Fig_T2-01P_packing.pdf`.
Tests: `ape_project/tests/test_packed.py`, 63 tests; whole suite 187 passed (`results/logs/ape_test_packed.log`).

**Correctness and security are unchanged.** 1,000/1,000 bills equal the reference in every variant; the
abuse matrix gives the same outcome and the same revert reason as the unpacked contract in 96/96 cells.

**Gas per session** (register + pay to a recipient that already holds tokens; 990 sessions paired with the
same session of T2-01; gas is deterministic, so the saving is identical in all 990 sessions):

| Variant | Unpacked (T2-01) | Packed | Saving | Estimate (Part A) | Packed vs estimate |
|---|---:|---:|---:|---:|---:|
| B | 182,469 | 129,687 | -52,782 (-28.9%) | 130,069 | -0.29% |
| G | 204,750 | 132,708 | -72,042 (-35.2%) | 133,250 | -0.41% |
| H | 256,002 | 154,562 | -101,440 (-39.6%) | 155,402 | -0.54% |
| B2 | 253,537 | 132,837 | -120,700 (-47.6%) | 133,837 | -0.75% |
| F2 | 229,496 | 157,454 | -72,042 (-31.4%) | 157,996 | -0.34% |
| F | 278,283 | 157,583 | -120,700 (-43.4%) | 158,583 | -0.63% |

Register (packed): 77,544 (B, G), 77,586 (B2), 99,737 (F2), 99,779 (H, F); within 0.17-0.39% of the estimate.
Pay (packed, known recipient): 52,142 (B) to 57,803 (F); within 0.40-1.24% of the estimate. The estimate is
slightly high everywhere because it ignores that the packed contract also skips a few warm reads.
Cost of packing: deployment +99,638 gas (1,392,989-1,393,025), runtime 5,207 -> 5,666 bytes, and two new
range checks (service fee and discount < 2^48 fen).

**Variant comparisons in the two layouts** (paired per session, `Tab_T2-01P_ratio.csv`):

| Comparison | Unpacked | Packed |
|---|---:|---:|
| F / B (registered H4 ratio) | 1.525 | **1.215** |
| B2 / B | 1.389 | 1.024 |
| F2 / B2 | **0.905** (-24,041) | **1.185** (+24,617) |
| F / B2 | 1.098 (+24,746) | 1.186 (+24,746) |
| F / F2 | 1.213 (+48,787) | 1.001 (+129) |

**What this shows.**

1. The estimate made before the run held: every variant is within -0.29% to -0.75% of it per session.
2. Packing saves 29-48% of gas per session without changing any bill or any outcome of the abuse matrix.
3. Packed, the plain energy and start cost almost nothing (F - F2 = +129 gas; B2 - B = +3,150), because they
   fit in spare bits of word1. The redundancy of feedback item 2 is a property of the unpacked layout.
4. **The cost of the hash does not depend on the layout:** F - B2 = +24,746 gas in both layouts (one 256-bit
   slot at registration, its read and the SHA-256 at payment). What changes is the denominator: packed, the
   hash adds 18.6% over the strong baseline; unpacked, F2 was 9.5% cheaper than B2 only because B2 paid for
   two full slots that packing removes.
5. For H4: the registered ratio F/B = 1.525 is outside [1.45, 1.60] once the session is packed (1.215). H4 is a
   statement about one storage layout. The layout-independent result is the absolute cost of I2a: about
   +24,700 gas per session (one slot + one SHA-256).

**Limits.** One exploratory run (not registered in Week 4; `results/DEVIATIONS.md` row 8); no T5-01 on the
packed layout (gas per call is deterministic and storage is per-session, so no state-size effect is expected,
but it was not measured); a Sepolia deployment was not tested.
