"""Raw results -> table for T4-06Q (operator commits false data, quantified). Never edit raw files.

    python3 -I scripts/aggregate_t4_06q.py [results_dir]

Plan and pass criteria: docs/T4-06Q_PLAN.md (commit 5a87a8d, fixed before any run).
  P1 falsified payments accepted (recorded limitation, no criterion)
  P2 measured impact = impact predicted by the bill formula (200/200)
  P3 audit B (record hash recomputed from the true record) detects 200/200 falsified, 0/200 false alarms
  P4 audit A (amount vs expected_bills.csv) per class, against the prediction written before the run
  P5 largest bill of one falsified registration: 120,660 fen
"""
import sys
from pathlib import Path

import pandas as pd
from scipy import stats

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results"
RAW, TAB = ROOT / "raw", ROOT / "tables"


def write(df, stem, caption):
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / f"{stem}.csv", index=False)
    with open(TAB / f"{stem}.tex", "w", encoding="utf-8") as f:
        f.write(df.to_latex(index=False, float_format="%.4g", caption=caption, label=f"tab:{stem}", na_rep="--",
                            escape=True))
    print(f"wrote {stem}.csv/.tex ({len(df)} rows)")


def miss_upper(k_missed, n, alpha=0.05):
    """One-sided exact 95% upper bound on the miss rate (0 missed of 200 gives 1.49%)."""
    return 1.0 if k_missed == n else float(stats.beta.ppf(1 - alpha, k_missed + 1, n - k_missed))


def main():
    d = pd.read_csv(RAW / "T4-06Q_sessions.csv")
    rows = []
    order = ["E50", "E10", "E+10", "E1", "S", "all falsified", "control", "bound"]
    groups = {c: d[d.cls == c] for c in ["E50", "E10", "E+10", "E1", "S", "control", "bound"]}
    groups["all falsified"] = d[d.group == "falsified"]
    for c in order:
        g = groups[c]
        n = len(g)
        rows.append(dict(
            cls=c, n=n, accepted=int(g.accepted.sum()),
            impact_matches_prediction=int(g.impact_matches_prediction.sum()),
            impact_sum_fen=int(g.impact_fen.sum()), impact_median_fen=float(g.impact_fen.median()),
            impact_min_fen=int(g.impact_fen.min()), impact_max_fen=int(g.impact_fen.max()),
            impact_pct_of_reference=100 * g.impact_fen.sum() / g.reference_fen.sum(),
            auditA_detected=int(g.auditA_detected.sum()), auditA_predicted=int(g.auditA_predicted.sum()),
            auditB_detected=int(g.auditB_detected.sum()),
            auditB_miss_upper95_pct=None if c in ("control", "bound") else 100 * miss_upper(n - int(g.auditB_detected.sum()), n),
            settled_fen=int(g.event_amount_fen.sum())))
    t = pd.DataFrame(rows)
    write(t, "Tab_T4-06Q",
          "T4-06Q: operator registers a falsified record with a matching hash (variant F, Anvil 1.5.1); impact = "
          "settled amount minus the reference bill of the true record (fen); audit A compares amounts with the "
          "reference bills, audit B recomputes the record hash from the true record. For the control group "
          "auditB\\_detected counts false alarms.")
    f, c, b = groups["all falsified"], groups["control"], groups["bound"].iloc[0]
    print(f"P1 {int(f.accepted.sum())}/{len(f)} | P2 {int(f.impact_matches_prediction.sum())}/{len(f)} | "
          f"P3 {int(f.auditB_detected.sum())}/{len(f)}, false alarms {int(c.auditB_detected.sum())}/{len(c)} | "
          f"P5 {b.event_amount_fen} fen")


if __name__ == "__main__":
    main()
