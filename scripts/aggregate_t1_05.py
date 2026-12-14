"""T1-05 (DEVIATIONS row 28, plan docs/T1-05_PLAN.md): raw aggregates -> tables. Never edit raw files by hand.

    python3 -I scripts/aggregate_t1_05.py [results_dir]

  Tab_T1-05_match        our energy charge and gross vs the operator's, both rules; all / crossing / non-crossing
  Tab_T1-05_consistency  the operator's own record: electricity + service = gross, paid vs gross
  Tab_T1-05_rates_tier   implied operator rates (CNY/kWh, E >= 1 kWh) per published start tier
  Tab_T1-05_rates_month  implied operator rates per month
  Tab_T1-05_rule         which rule fits the crossing sessions after scaling by k (global and per month)
Population: all 350,085 eligible rows (a census, so no confidence intervals). Skips quietly without raw files.
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results"
RAW, TAB = ROOT / "raw", ROOT / "tables"
DROP = ["scenario_id", "git_commit", "run_date"]


def write(df, stem, caption):
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / f"{stem}.csv", index=False)
    with open(TAB / f"{stem}.tex", "w", encoding="utf-8") as f:
        f.write(df.to_latex(index=False, float_format="%.4g", caption=caption, label=f"tab:{stem}", na_rep="--",
                            escape=True))
    print(f"wrote {stem}.csv/.tex ({len(df)} rows)")


def main():
    if not (RAW / "T1-05_summary.csv").exists():
        return
    s = pd.read_csv(RAW / "T1-05_summary.csv").drop(columns=DROP)
    m = s[s.subset.isin(["all", "crossing", "non-crossing"])].copy()
    for c in ("exact", "within1", "over1"):
        m[f"{c}_pct"] = 100 * m[c] / m.n
    write(m[["subset", "comparison", "n", "exact", "exact_pct", "within1", "within1_pct", "diff_median", "diff_p10",
             "diff_p90", "rel_median_pct", "rel_p10_pct", "rel_p90_pct", "total_ratio_minus1_pct"]],
          "Tab_T1-05_match",
          "T1-05: operator amount minus our bill (fen) on all 350,085 eligible sessions; energy charge and gross, "
          "start-time and pro-rata rule (our gross uses the experimental 20 fen service fee)")

    g = pd.read_csv(RAW / "T1-05_groups.csv")
    tot = g[["n", "elec_plus_serv_eq_gross", "paid_eq_gross", "paid_lt_gross", "paid_gt_gross", "op_elec", "op_serv",
             "op_gross", "op_paid", "elec_start", "elec_pro", "energy_wh"]].sum()
    write(pd.DataFrame([dict(sessions=int(tot.n), elec_plus_service_equals_gross=int(tot.elec_plus_serv_eq_gross),
                             paid_equals_gross=int(tot.paid_eq_gross), paid_below_gross=int(tot.paid_lt_gross),
                             paid_above_gross=int(tot.paid_gt_gross), operator_energy_cny=tot.op_elec / 100,
                             operator_service_cny=tot.op_serv / 100, operator_gross_cny=tot.op_gross / 100,
                             operator_paid_cny=tot.op_paid / 100, ours_energy_start_cny=tot.elec_start / 100,
                             ours_energy_prorata_cny=tot.elec_pro / 100, energy_mwh=tot.energy_wh / 1e6)]),
          "Tab_T1-05_consistency", "T1-05: the operator's own record on 350,085 eligible sessions, and totals")

    r = pd.read_csv(RAW / "T1-05_rates.csv").drop(columns=DROP)
    t = r[r.by == "tier"].copy()
    t = t.pivot(index=["key", "published_rate"], columns="component",
                values=["n", "median", "p10", "p90", "share_within_1pct_of_median"]).reset_index()
    t.columns = ["_".join(c).strip("_") for c in t.columns]
    t = t.rename(columns={"key": "tier_rate_1e4"})
    t["elec_median_vs_published_pct"] = 100 * (t.median_r_elec / t.published_rate - 1)
    write(t, "Tab_T1-05_rates_tier",
          "T1-05: implied operator rates (CNY/kWh; sessions with E >= 1 kWh) per published start tier")
    mo = r[r.by == "month"].pivot(index="key", columns="component",
                                  values=["n", "median", "p10", "p90", "share_within_1pct_of_median"]).reset_index()
    mo.columns = ["_".join(c).strip("_") for c in mo.columns]
    write(mo.rename(columns={"key": "month"}), "Tab_T1-05_rates_month",
          "T1-05: implied operator rates per month (CNY/kWh; E >= 1 kWh; share within 1\\% of the month's median)")

    u = pd.read_csv(RAW / "T1-05_rule.csv").drop(columns=DROP)
    u["closer_prorata_pct"] = 100 * u.closer_prorata / u.n_crossing
    write(u, "Tab_T1-05_rule",
          "T1-05: crossing sessions, operator energy charge vs our two rules scaled by k (k from non-crossing "
          "sessions, globally and per month)")


if __name__ == "__main__":
    main()
