# Status of milestones M1-M4

The four milestones and their "done when" conditions are those of Table 6 in the Week 4 report (v6, 19/11/2026).
"Reached" is the date of the commit that satisfies the last condition, taken from `git log` (author dates, UTC+7).
Each row can be checked with `git show <commit>`; nothing here is an estimate.

| Milestone | Done when (Week 4, Table 6) | Planned | Reached | Git tag / commit | Difference |
|---|---|---|---|---|---|
| M1 Implementation done | contract and pipeline run on Anvil; all T3 tests pass | 29/11 | 03/12 | `f4fc44c` | +4 days |
| M2 Configuration frozen | contract, tariff, fee and scripts tagged v1.0; no change except bug fixes | 30/11 | 03/12 | tag `m2-freeze` = `9f8fd3c` | +3 days |
| M3 Tests completed | T1-T7 run with the numbers in Table 4; raw CSV and logs saved | 06/12 | 04/12 | `291c0f3` (last registered scenario) | -2 days |
| M4 Analysis written | results compared with Table 5; deviations explained; draft of final report | 09/12 | 08/12 | tag `v1.0-report` = `d6bf05e` | -1 day |

## Evidence per milestone

**M1 (03/12, `f4fc44c`).** The condition has two parts.
- Contract and pipeline on Anvil: first run on the 2-vCPU sandbox on 19/11 (commit `f97fd06`, reported in Week 4); re-run on the first author's laptop on 02/12 (commit `e540f8d`: 14 Ape tests pass, 1,100/1,100 bills, DEVIATIONS row 1).
- All T3 tests pass: the Table 2 and Table 3 cases were written as 86 ID-named tests (`ape_project/tests/test_t3_t4_plan.py`) and run together with the earlier tests in commit `f4fc44c`: 273 of 273 pass, 0 failures, 0 errors (`results/raw/T3_T4_tests.xml`, timestamp 2026-12-03 07:42 UTC). This is the date the last part of M1 was met, which is why M1 is 03/12 and not 19/11 or 02/12.
- Order of events: M2 was tagged (13:29) before the last M1 test was committed (14:59) on the same day. Between `9f8fd3c` and `f4fc44c` the two contract files `ChargeLedger.vy` and `CLTToken.vy` did not change (`git diff 9f8fd3c f4fc44c -- ape_project/contracts pilot/contracts` lists only two new files: `ChargeLedgerPacked.vy`, a separate exploratory variant, and `ReentrantToken.vy`, used by tests only), so the freeze stayed valid.

**M2 (03/12, `m2-freeze` = `9f8fd3c`).** Moved from 30/11 because of the two [High] items of the Week 4 feedback (DEVIATIONS rows 2, 3 and 7). The tag is named `m2-freeze`, not `v1.0` as in the Week 4 wording. `ChargeLedger.vy` and `CLTToken.vy` are unchanged since this commit.

**M3 (04/12, `291c0f3`).** Every scenario of Table 4 has a raw file and a log in `results/raw/` and `results/logs/`:
- 03/12: T1-01, T1-02, T2-02, T3, T4-01..07 (`f4fc44c`); T7-01, T6-01 (`36f15bd`); T1-03, T2-01, T5-01 (`9f8fd3c`); T2-01P exploratory (`683c66e`).
- 03/12-04/12: T5-02 and T6-02 on Sepolia, in window A (interrupted by an empty faucet wallet, DEVIATIONS rows 17-18) and window B; 100 register + 100 pay, 0 failures, read-back 100/100 (`a8d647f`, results `291c0f3`).
- Not run as registered: the browser (React dashboard) part of T6-01; the read-back is a Python script (DEVIATIONS row 14).
- Added after the milestone and not part of Table 4: T4-06Q (`d24c1d8`, 04/12), supplementary Amsterdam-schedule gas runs (`96a859c`, 04/12), T1-01X independent reference bill (`afa76a4`, `8706636`, 05/12).

**M4 (08/12, `v1.0-report` = `d6bf05e`).**
- Results compared with Table 5: the hypothesis verdict table of the report (H1, H3, H3b, H4 supported; H5 rejected on the gas criterion; H6 inconclusive).
- Deviations explained: `results/DEVIATIONS.md`, 25 rows.
- Draft of the final report: the Week 5 report (Springer LNCS, 15 pages on Overleaf, compiled 08/12) describes the repository at this tag.
- Not yet done at this date: confirmation of the second author on his contribution and an independent re-run of `make results` on his machine.

## Why the dates moved

M1 and M2 are later than planned because the [High] items of the Week 4 feedback changed the contract and the registered plan on 03/12 (DEVIATIONS rows 2-7). M3 and M4 are earlier than planned: all registered runs, including the Sepolia windows, were finished by 04/12, and the report was compiled on 08/12. The planned dates are those of the Week 4 report; none was edited afterwards.
