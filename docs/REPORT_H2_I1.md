# Report text for Week 4 feedback item 4: H2 and I1 (draft for the Week 5 LNCS report)

> **Feedback [Medium].** H2 (the stratified sample represents the population better than the first 100
> sessions) is true by the way the sample is drawn and has nothing to do with blockchain. Keep it as a
> data-quality check, but do not present I1 as an improvement on a par with I2.

**Decision.** ChargeLedger has **one** improvement, I2, split into two switches (I2a record hash, I2b one-time
settlement). The stratified sample (former I1) becomes part of the data preparation, and H2 becomes the
data-quality check **C1**. C1 is a precondition for the gas and bill statistics; it is not evidence for the
design and is not counted among the results. Hypothesis IDs H1, H3-H6 are kept unchanged so that every
reference in the Week 4 plan, `results/` and `RESULTS_MANIFEST.csv` stays valid. Recorded in
`results/DEVIATIONS.md` row 9.

---

## Part 0 row

| # | Comment (priority) | What we changed | Evidence |
|---|---|---|---|
| 4 | [Medium] H2 is true by construction of the sample and is unrelated to blockchain; keep it as a data-quality check, do not treat I1 as an improvement like I2 | I1 removed from the list of improvements (now "data preparation"); H2 renamed to data-quality check C1 and moved out of the hypotheses; its failure leads to redrawing the sample, not to rejecting a claim about ChargeLedger. ChargeLedger keeps one improvement, I2 (I2a hash, I2b one-time flag) | Sections 1.1, 1.2 Step 1, 2.1, T1-02, Table 5; `results/DEVIATIONS.md` row 9 |

---

## Replacements (Week 4 report v6 -> Week 5 report)

| # | Where (Week 4 v6) | Week 4 text | Replace with |
|---|---|---|---|
| 1 | Fig. 1 caption (p. 3) | "(I1, I2 = improvements; F3, F4 = lecturer feedback items 3 and 4)" | "(I2a, I2b = the two switches of improvement I2; F3, F4 = lecturer feedback items 3 and 4)". **In the figure itself**, relabel the Step 1 tag "I1" to "data prep." |
| 2 | Step 1 heading | "Step 1 - Load and prepare Jiaxing records (off-chain) - I1, feedback 3" | "Step 1 - Load and prepare Jiaxing records (off-chain) - data preparation, feedback 3" |
| 3 | Step 1, row "Improvement" | "I1 (real-data replay) with feedback 3." | "None: data preparation. The stratified sample makes the gas and bill statistics representative (checked by C1, T1-02); it does not change what the system does." |
| 4 | Table 1 (RQ/hypotheses), row RQ2/H2 | "RQ2 H2. The 1,000-session stratified sample represents the eligible population ... while the first-100 replay does not." | Remove the row from the hypothesis table. Add one sentence under the table: "Data-quality check C1 (formerly H2): the 1,000-session stratified sample matches the eligible population (KS D <= 0.043, each tier share within +-3 points, 72/72 strata). C1 is a precondition for T2-01 and T5-01, not a hypothesis about ChargeLedger." |
| 5 | Table 2 (scenarios), row T1-01, column "Linked to" | "H1, H2, I1" | "H1, I2" |
| 6 | Table 2, row T1-02 | "Representativeness of the 1,000-session sample vs first-100 replay", linked to H2 | "Data-quality check C1: the 1,000-session sample vs the eligible population (not a hypothesis)", linked to "C1" |
| 7 | T1-02 heading and objective | "T1-02 - Representativeness of the sample (I1, feedback 3)"; "Show that the stratified sample is a better basis ... (H2)." | "T1-02 - Data-quality check C1 (feedback 3)"; "Check that the stratified sample used for the gas and bill statistics covers the eligible population. That the first-100 replay does not is expected from how it was drawn and is reported only as context." |
| 8 | T1-02 pass/fail | "Any bound broken for the stratified sample rejects H2." | "If any bound is broken, the sample is redrawn (larger n, or stratified by tariff tier) before the M2 runs. No hypothesis about the contract depends on the outcome." |
| 9 | Table 5 (expected results), row H2 | "H2 stratified D <= 0.043 ... any bound broken ... increase n or stratify by tier" | Move below the table as "C1 (data check): D <= 0.043, tier shares within +-3 points, 72/72 strata; on failure redraw the sample." Not part of the "Expected vs observed" verdicts. |

## Wording for the introduction / contributions

> ChargeLedger adds one mechanism to the manual-input settlement flow of Akhter et al. [2]: improvement I2,
> made of a record commitment checked at payment (I2a) and a one-time settlement flag (I2b). Each part is a
> switch, so the evaluation measures what each prevents and what each costs against a weak baseline (B) and
> against a careful baseline without a hash (B2). The sessions replayed are a stratified sample of the
> Jiaxing data; its representativeness is checked (C1) but is not claimed as a contribution.

## Still to do for C1
T1-02 (C1) has no result file in `results/` yet; the Week 4 report quotes the pilot value D = 0.028. Before
the report cites C1 it should be run from `data_prep/sample_stratified.py` (1 + 30 seeds) into
`results/raw/T1-02_*.csv`, like the other scenarios.
