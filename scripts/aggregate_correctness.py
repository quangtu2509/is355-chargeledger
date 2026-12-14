"""Raw results -> tables for the correctness, data-check, sensitivity and test scenarios. Never edit raw files.

    python3 -I scripts/aggregate_correctness.py [results_dir]

  T1-01 (H1)  contract bill vs reference bill: mismatches per variant and check, exact 95% upper bound,
              mismatches per month and district (registered criterion: 0 in 1,100 and in every stratum)
  T1-02 (C1)  data-quality check: KS distance, tier shares, coverage for seed 355 and the spread over 31 seeds
  T2-02 (H6)  start-time vs pro-rata billing: total difference with stratified-bootstrap 95% CI, crossing share
  T3 / T4     JUnit XML of the Ape suite + T4-07 off-chain cases -> passed / total per registered scenario ID
  T6-01 (H1)  end to end on Anvil, 3 fresh runs: time per stage (mean, SD, t-based 95% CI, n = 3), row matches
  T7-01 (H1)  quotes under 3 tariff vectors x (1,000 strat sessions + 56 boundary + 200 random cases)
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results"
RAW, TAB = ROOT / "raw", ROOT / "tables"
CHECKS = ["quote_ok", "quote_payload_ok", "event_ok", "debit_ok", "credit_ok"]


def write(df, stem, caption):
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / f"{stem}.csv", index=False)
    with open(TAB / f"{stem}.tex", "w", encoding="utf-8") as f:
        f.write(df.to_latex(index=False, float_format="%.4g", caption=caption, label=f"tab:{stem}", na_rep="--",
                            escape=True))
    print(f"wrote {stem}.csv/.tex ({len(df)} rows)")


def cp_upper(k, n, alpha=0.05):
    """One-sided exact 95% upper bound, as registered in Week 4 (k = 0 gives 1 - 0.05^(1/n) = 0.27% at n = 1,100)."""
    return 1.0 if k == n else float(stats.beta.ppf(1 - alpha, k + 1, n - k))


def cp_two_sided(k, n, alpha=0.05):
    """Exact two-sided Clopper-Pearson interval for k successes in n trials."""
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return lo, hi


# ------------------------------------------------------------------ T1-01
def t1_01():
    d = pd.read_csv(RAW / "T1-01_bills.csv")
    rows = []
    for v, g in d.groupby("variant", sort=False):
        n = len(g)
        mism = int((g.all_match == 0).sum())
        by_m = g.groupby("month").all_match.apply(lambda s: int((s == 0).sum()))
        by_d = g.groupby("district").all_match.apply(lambda s: int((s == 0).sum()))
        rows.append(dict(variant=v, sessions=n, replay100=int((g.set == "replay100").sum()),
                         strat=int((g.set == "strat").sum()),
                         **{c.replace("_ok", "_mismatch"): int((g[c] == 0).sum()) for c in CHECKS},
                         sessions_with_any_mismatch=mism, upper95_one_sided_mismatch_pct=100 * cp_upper(mism, n),
                         months=g.month.nunique(), months_with_mismatch=int((by_m > 0).sum()),
                         districts=g.district.nunique(), districts_with_mismatch=int((by_d > 0).sum()),
                         tiers=g.rate.nunique(), total_reference_clt=g.reference_amount_fen.sum() / 100,
                         total_settled_clt=g.event_amount_fen.sum() / 100))
    write(pd.DataFrame(rows), "Tab_T1-01_bills",
          "T1-01 (H1): contract bill vs independent TOU reference on all manifest sessions; one deterministic "
          "run per variant; a session matches when quote, quote\\_payload, event amount, payer debit and recipient "
          "credit all equal the reference; upper bound = exact one-sided 95\\% bound of the mismatch rate")
    first = d[d.all_match == 0].head(1)
    if len(first):
        print("FIRST MISMATCH:", first.to_dict("records")[0])


# ------------------------------------------------------------------ T1-02 (C1)
def t1_02():
    d = pd.read_csv(RAW / "T1-02_draws.csv")
    bounds = {"ks_d_energy": ("<=", 0.043), "tier_share_maxabs_pts": ("<=", 3.0), "strata_covered": (">=", 72)}
    s = d[d.method == "stratified"]
    rows = []
    for metric in ["ks_d_energy", "tier_share_diff_pts_offpeak", "tier_share_diff_pts_normal",
                   "tier_share_diff_pts_sharp", "tier_share_maxabs_pts", "strata_covered", "posts_covered"]:
        x = s[s.metric == metric].value
        main = float(s[(s.metric == metric) & (s.seed == 355)].value.iloc[0])
        rep = float(d[(d.method == "replay100") & (d.metric == metric)].value.iloc[0])
        op, b = bounds.get(metric, ("", np.nan))
        over = int((x > b).sum()) if op == "<=" else int((x < b).sum()) if op == ">=" else np.nan
        rows.append(dict(metric=metric, seed355=main, seeds=len(x), mean_31=x.mean(), sd_31=x.std(ddof=1),
                         min_31=x.min(), max_31=x.max(), bound=f"{op} {b:g}" if op else "--",
                         seeds_outside_bound=over, replay100=rep))
    write(pd.DataFrame(rows), "Tab_T1-02_C1",
          "T1-02 (data-quality check C1): 1,000-session stratified sample vs the 350,085 eligible sessions; seed "
          "355 is the sample used in every run, the 31 columns give the spread over seeds 355-385; replay100 "
          "(first 100 sessions) for context only")


# ------------------------------------------------------------------ T2-02 (H6)
def t2_02():
    d = pd.read_csv(RAW / "T2-02_sessions.csv")
    b = pd.read_csv(RAW / "T2-02_bootstrap.csv")
    tot = 100 * (d.gross_start_fen.sum() / d.gross_prorata_fen.sum() - 1)
    tot_e = 100 * (d.energy_charge_start_fen.sum() / d.energy_charge_prorata_fen.sum() - 1)
    lo, hi = np.percentile(b.total_gross_diff_pct, [2.5, 97.5])
    lo_e, hi_e = np.percentile(b.total_energy_charge_diff_pct, [2.5, 97.5])
    clo, chi = np.percentile(b.crossing_share, [2.5, 97.5])
    cr = d[d.crosses_rate_change == 1]
    rows = [
        dict(quantity="total gross difference, start rule vs pro-rata (%)", value=tot, ci95_low=lo, ci95_high=hi,
             registered_criterion="within +-3%", n=len(d)),
        dict(quantity="total energy-charge difference (%)", value=tot_e, ci95_low=lo_e, ci95_high=hi_e,
             registered_criterion="--", n=len(d)),
        dict(quantity="share of sessions crossing a tariff change", value=d.crosses_rate_change.mean(),
             ci95_low=clo, ci95_high=chi, registered_criterion="0.20-0.30", n=len(d)),
        # same share, exact two-sided Clopper-Pearson interval (added 14/12/2026, DEVIATIONS row 26)
        dict(quantity="share of sessions crossing a tariff change, Clopper-Pearson 95% CI",
             value=d.crosses_rate_change.mean(), ci95_low=cp_two_sided(int(d.crosses_rate_change.sum()), len(d))[0],
             ci95_high=cp_two_sided(int(d.crosses_rate_change.sum()), len(d))[1], registered_criterion="--",
             n=len(d)),
        dict(quantity="crossing sessions: median per-session gross difference (%)",
             value=cr.rel_diff_gross_pct.median(), ci95_low=np.nan, ci95_high=np.nan, registered_criterion="--",
             n=len(cr)),
        dict(quantity="crossing sessions: p10 / p90 per-session difference (%)",
             value=np.nan, ci95_low=cr.rel_diff_gross_pct.quantile(.1), ci95_high=cr.rel_diff_gross_pct.quantile(.9),
             registered_criterion="--", n=len(cr)),
        dict(quantity="crossing sessions billed higher by the start rule (%)",
             value=100 * (cr.diff_fen > 0).mean(), ci95_low=np.nan, ci95_high=np.nan, registered_criterion="--",
             n=len(cr)),
        dict(quantity="non-crossing sessions with |difference| > 1 fen", value=int(
            (d[d.crosses_rate_change == 0].diff_fen.abs() > 1).sum()), ci95_low=np.nan, ci95_high=np.nan,
             registered_criterion="0", n=int((d.crosses_rate_change == 0).sum())),
    ]
    write(pd.DataFrame(rows), "Tab_T2-02_sensitivity",
          f"T2-02 (H6): on-chain start-time tier vs pro-rata billing by duration on the 1,000 stratified sessions; "
          f"95\\% CI from {len(b)} bootstrap resamples within district x month strata (percentile method)")


# ------------------------------------------------------------------ T3 / T4
# Tests written before the ID-named file, mapped to the scenario they exercise (Week 4 Tables 2 and 3).
OLD = {
    "test_register_valid_emits_event": "T3-01", "test_register_not_operator_reverts": "T3-01",
    "test_register_duplicate_reverts": "T3-02", "test_quote_matches_reference": "T3-05",
    "test_pay_valid_moves_tokens_and_emits": "T3-06", "test_pay_twice_reverts_and_balance_unchanged": "T3-08",
    "test_pay_tampered_energy_reverts": "T3-08", "test_pay_wrong_payer_reverts": "T3-06",
    "test_pay_wrong_quote_reverts": "T3-07", "test_set_tariff_only_owner": "T3-10",
    "test_boundary_inputs_revert": "T3-03",
    "test_flags": "T3-V", "test_storage_follows_flags": "T3-V", "test_valid_register_and_pay": "T3-06",
    "test_duplicate_settlement": "T4-01", "test_tamper_matrix": "T4-02", "test_f2_quote_is_calculator": "T3-05",
    "test_quote_payload_matches_pay": "T3-05", "test_quote_payload_tamper": "T4-02",
    "test_quote_payload_after_settlement": "T4-01", "test_quote_payload_unknown_session": "T3-05",
}
FUNCTION = {"T3-01": "register_session", "T3-02": "register_session", "T3-03": "register_session",
            "T3-04": "register_session", "T3-05": "quote / quote_payload", "T3-06": "pay_session",
            "T3-07": "pay_session", "T3-08": "pay_session", "T3-09": "set_operator", "T3-10": "set_tariff",
            "T3-11": "CLT mint, transfer", "T3-12": "CLT approve, transferFrom",
            "T3-V": "variant flags and storage (B, H, G, F, B2, F2)",
            "T4-01": "duplicate settlement", "T4-02": "tampered payload", "T4-03": "unauthorised callers",
            "T4-04": "boundary inputs", "T4-05": "reentrancy through the token",
            "T4-06": "operator commits false data (outside the design)",
            "T4-07": "off-chain source file altered (hash gate)",
            "T2-01P": "packed layout ChargeLedgerPacked.vy (regression of T3/T4 cases)"}


def scenario_of(name, file):
    base = name.split("[")[0]
    m = re.match(r"test_(T[34])_(\d\d)_", base)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    if "test_packed" in file:
        return "T2-01P"
    return OLD.get(base, "unmapped")


def t3_t4():
    root = ET.parse(RAW / "T3_T4_tests.xml").getroot()
    rows = []
    for tc in root.iter("testcase"):
        file = tc.get("classname", "")
        status = "failed" if tc.find("failure") is not None or tc.find("error") is not None else \
                 "skipped" if tc.find("skipped") is not None else "passed"
        sid = scenario_of(tc.get("name"), file)
        rows.append(dict(scenario_id=sid, function=FUNCTION.get(sid, ""), test_file=file.split(".")[-1],
                         test=tc.get("name"), status=status, seconds=float(tc.get("time", 0))))
    off = RAW / "T4-07_cases.csv"                  # off-chain hash gate (experiments/run_t4_07.py)
    if off.exists():
        for r in pd.read_csv(off).itertuples():
            rows.append(dict(scenario_id="T4-07", function="", test_file="run_t4_07.py", test=f"{r.test_id} {r.case}",
                             status="passed" if r.passed == 1 else "failed", seconds=0.0))
    cases = pd.DataFrame(rows)
    write(cases, "Tab_T3_T4_cases", "T3/T4: every Ape test case with its scenario ID and status (from JUnit XML)")
    order = sorted(cases.scenario_id.unique(), key=lambda s: (s[:2] != "T3", s[:2] != "T4", s))
    summ = []
    for sid in order:
        g = cases[cases.scenario_id == sid]
        summ.append(dict(scenario_id=sid, function=FUNCTION.get(sid, ""), test_cases=len(g),
                         passed=int((g.status == "passed").sum()), failed=int((g.status == "failed").sum()),
                         skipped=int((g.status == "skipped").sum())))
    summ.append(dict(scenario_id="total", function="", test_cases=len(cases),
                     passed=int((cases.status == "passed").sum()), failed=int((cases.status == "failed").sum()),
                     skipped=int((cases.status == "skipped").sum())))
    write(pd.DataFrame(summ), "Tab_T3_T4_summary",
          "T3/T4: Ape test cases (T4-07: off-chain hash-gate cases) per registered scenario (passed / total; parametrised cases counted separately; "
          "T4-03 and T4-04 also contain 200 random callers and 200 Hypothesis examples inside one case each)")
    assert (cases.scenario_id != "unmapped").all(), cases[cases.scenario_id == "unmapped"].test.tolist()


# ------------------------------------------------------------------ T6-01
def t6_01():
    r = pd.read_csv(RAW / "T6-01_runs.csv")
    s = pd.read_csv(RAW / "T6-01_sessions.csv")
    order = list(dict.fromkeys(r.stage))
    rows = []
    for st in order:
        x = r[r.stage == st].seconds.to_numpy(dtype=float)
        n, m, sd = len(x), x.mean(), x.std(ddof=1)
        h = stats.t.ppf(0.975, n - 1) * sd / np.sqrt(n)
        rows.append(dict(stage=st, runs=n, runs_ok=int(r[r.stage == st].ok.sum()), mean_s=m, sd_s=sd,
                         ci95_low_s=m - h, ci95_high_s=m + h))
    tot = r.groupby("run").seconds.sum().to_numpy()
    h = stats.t.ppf(0.975, len(tot) - 1) * tot.std(ddof=1) / np.sqrt(len(tot))
    rows.append(dict(stage="total", runs=len(tot), runs_ok=int((r.groupby("run").ok.min() == 1).sum()),
                     mean_s=tot.mean(), sd_s=tot.std(ddof=1), ci95_low_s=tot.mean() - h, ci95_high_s=tot.mean() + h))
    write(pd.DataFrame(rows), "Tab_T6-01_stages",
          "T6-01 (H1): end-to-end run on a fresh Anvil node, raw CSV to event read-back, 1,100 sessions, variant F; "
          "seconds per stage on the laptop (mean, SD, t-based 95\\% CI over n = 3 runs; Anvil time, not blockchain "
          "latency); runs\\_ok = runs whose stage check passed")
    per = []
    for run, g in s.groupby("run"):
        per.append(dict(run=run, sessions=len(g), rows_match=int(g.match.sum()), events=int(g.events.sum()),
                        strat_total_clt=g[g.set == "strat"].event_amount_fen.sum() / 100,
                        replay100_total_clt=g[g.set == "replay100"].event_amount_fen.sum() / 100))
    write(pd.DataFrame(per), "Tab_T6-01_runs",
          "T6-01: per run, settled events read back and compared with the reference bills "
          "(expected totals 14,148.59 and 1,212.36 CLT)")


# ------------------------------------------------------------------ T7-01
def t7_01():
    d = pd.read_csv(RAW / "T7-01_quotes.csv")
    rows = []
    for (v, ct), g in d.groupby(["vector", "case_type"], sort=False):
        mism = int((g.match == 0).sum())
        rows.append(dict(vector=v, case_type=ct, cases=len(g), mismatches=mism,
                         upper95_one_sided_pct=100 * cp_upper(mism, len(g)),
                         strata=g[g.district.notna()].groupby(["district", "month"]).ngroups if ct == "stratum" else np.nan,
                         months=g.month.nunique() if ct == "stratum" else np.nan,
                         districts=g.district.nunique() if ct == "stratum" else np.nan,
                         min_per_stratum=g.groupby(["district", "month"]).size().min() if ct == "stratum" else np.nan))
    write(pd.DataFrame(rows), "Tab_T7-01_quotes",
          "T7-01 (H1): contract quote and quote\\_payload vs the Python reference under three tariff vectors "
          "(A real, B flat 9,014, C 2,000/8,000/15,000); variant F; one deterministic run; upper bound = exact "
          "one-sided 95\\% bound of the mismatch rate")


if __name__ == "__main__":
    t1_01(); t1_02(); t2_02(); t3_t4(); t6_01(); t7_01()
