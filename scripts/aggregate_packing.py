"""T2-01P (packed layout, feedback item 3): raw -> tables, paired with the unpacked T2-01 run.

    python3 -I scripts/aggregate_packing.py [results_dir]

Per session = register + pay to a recipient that already holds tokens (pay state "overwrite"), as in
aggregate_h3_h4.py. Pairs are (variant, sample_id): the same session on the unpacked and the packed ledger,
and, inside the packed run, the same session on two variants. The estimate is the one committed before the
run (docs/PACKING.md, commit 1b896f1).
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results"
RAW, TAB, LOGS = ROOT / "raw", ROOT / "tables", ROOT / "logs"
ORDER = ["B", "G", "H", "B2", "F2", "F"]
# docs/PACKING.md Part A (commit 1b896f1): estimated saving per call, written before the run
EST_SAVING = {"register_session": {"B": 46_400, "G": 46_400, "F2": 46_400, "B2": 90_600, "H": 90_600, "F": 90_600},
              "pay_session": {"B": 6_000, "G": 25_100, "H": 10_000, "B2": 29_100, "F2": 25_100, "F": 29_100}}


def write(df, stem, caption):
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / f"{stem}.csv", index=False)
    with open(TAB / f"{stem}.tex", "w", encoding="utf-8") as f:
        f.write(df.to_latex(index=False, float_format="%.4g", caption=caption, label=f"tab:{stem}", na_rep="--",
                            escape=True))
    print(f"wrote {stem}.csv/.tex ({len(df)} rows)")


def per_session(df):
    """sample_id x variant table of register, pay (known recipient) and their sum."""
    reg = df[df.function == "register_session"].set_index(["contract", "sample_id"]).gas_used.rename("register")
    pay = df[(df.function == "pay_session") & (df.state == "overwrite")]
    pay = pay.set_index(["contract", "sample_id"]).gas_used.rename("pay")
    s = pd.concat([reg, pay], axis=1, join="inner")
    s["session"] = s.register + s.pay
    return s


def main():
    pk = pd.read_csv(RAW / "T2-01P_gas.csv")
    up = pd.read_csv(RAW / "T2-01_gas.csv")
    meta = json.load(open(LOGS / "T2-01P_meta.json"))
    sp, su = per_session(pk), per_session(up)
    j = sp.join(su, rsuffix="_unpacked", how="inner")
    rows = []
    for v in ORDER:
        a = j.loc[v]
        bills = pk[(pk.contract == v) & (pk.function == "pay_session")]
        est_reg = a.register_unpacked.mean() - EST_SAVING["register_session"][v]
        est_pay = a.pay_unpacked.mean() - EST_SAVING["pay_session"][v]
        rows.append(dict(
            variant=v, pairs=len(a), bills_ok=int(bills.bill_ok.sum()), sessions=len(bills),
            register_packed=a.register.mean(), register_unpacked=a.register_unpacked.mean(),
            pay_packed=a.pay.mean(), pay_unpacked=a.pay_unpacked.mean(),
            session_packed=a.session.mean(), session_unpacked=a.session_unpacked.mean(),
            saving_gas=(a.session_unpacked - a.session).mean(),
            saving_min=(a.session_unpacked - a.session).min(), saving_max=(a.session_unpacked - a.session).max(),
            saving_pct=100 * (1 - (a.session / a.session_unpacked).mean()),
            estimate_session_packed=est_reg + est_pay,
            diff_vs_estimate_pct=100 * (a.session.mean() / (est_reg + est_pay) - 1),
            register_diff_vs_estimate_pct=100 * (a.register.mean() / est_reg - 1),
            pay_diff_vs_estimate_pct=100 * (a.pay.mean() / est_pay - 1),
            deploy_gas=meta["deploy_gas"][v], runtime_bytes=meta["runtime_bytes"][v]))
    write(pd.DataFrame(rows), "Tab_T2-01P_gas",
          "Packed vs unpacked session layout: gas per session (register + pay, known recipient), paired by session")

    rat = []
    for v, b in [("B2", "B"), ("F2", "B"), ("F", "B"), ("F2", "B2"), ("F", "B2"), ("F", "F2"), ("G", "B"), ("H", "B")]:
        for layout, s in (("unpacked", su), ("packed", sp)):
            r = (s.loc[v].session / s.loc[b].session).dropna()
            d = (s.loc[v].session - s.loc[b].session).dropna()
            rat.append(dict(variant=v, baseline=b, layout=layout, n_pairs=len(r), ratio_mean=r.mean(),
                            ratio_min=r.min(), ratio_max=r.max(), diff_gas_mean=d.mean(),
                            pct_change=100 * (r.mean() - 1), sessions_cheaper=int((d < 0).sum())))
    write(pd.DataFrame(rat), "Tab_T2-01P_ratio",
          "Variant comparisons in the unpacked and the packed layout (paired per session)")

    m = pd.read_csv(RAW / "T2-01P_matrix.csv")
    mu = pd.read_csv(RAW / "T2-01_matrix.csv")
    cmp_ = m.merge(mu, on=["variant", "case"], suffixes=("_packed", "_unpacked"))
    out = pd.DataFrame([dict(variant=v, cases=len(g), blocked_packed=int(g.observed_blocked_packed.sum()),
                             blocked_unpacked=int(g.observed_blocked_unpacked.sum()),
                             as_predicted_packed=int((g.observed_blocked_packed == g.predicted_blocked_packed).sum()),
                             same_outcome_as_unpacked=int((g.observed_blocked_packed == g.observed_blocked_unpacked).sum()),
                             same_revert_reason=int((g.outcome_packed == g.outcome_unpacked).sum()))
                        for v, g in cmp_.groupby("variant", sort=False)]).set_index("variant").loc[ORDER].reset_index()
    write(out, "Tab_T2-01P_matrix", "Abuse matrix on the packed layout compared with the unpacked layout (16 cases)")


if __name__ == "__main__":
    main()
