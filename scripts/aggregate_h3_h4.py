"""Raw results -> tables for H3 and H4 (T1-03, T2-01, T5-01). Never edit raw files by hand.

    python scripts/aggregate_h3_h4.py [results_dir]   # reads <dir>/raw, writes <dir>/tables/Tab_*.csv + .tex

Statistics: acceptance rates with exact Clopper-Pearson 95% intervals; gas as mean, SD and t-based 95% CI;
variant comparisons as per-session paired ratios and differences (same session, same state history).
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results"
RAW, TAB, LOGS = ROOT / "raw", ROOT / "tables", ROOT / "logs"
ORDER = ["B", "H", "G", "F", "B2", "F2"]


def write(df, stem, caption):
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / f"{stem}.csv", index=False)
    with open(TAB / f"{stem}.tex", "w", encoding="utf-8") as f:
        f.write(df.to_latex(index=False, float_format="%.4g", caption=caption, label=f"tab:{stem}", na_rep="--",
                            escape=True))
    print(f"wrote {stem}.csv/.tex ({len(df)} rows)")


def clopper_pearson(k, n, alpha=0.05):
    lo = 0.0 if k == 0 else stats.beta.ppf(alpha / 2, k, n - k + 1)
    hi = 1.0 if k == n else stats.beta.ppf(1 - alpha / 2, k + 1, n - k)
    return lo, hi


def ci95(x):
    x = np.asarray(x, dtype=float)
    n, m = len(x), x.mean()
    if n < 2:
        return m, np.nan, np.nan, np.nan
    sd = x.std(ddof=1)
    h = stats.t.ppf(0.975, n - 1) * sd / np.sqrt(n)
    return m, sd, m - h, m + h


def t1_03():
    df = pd.read_csv(RAW / "T1-03_attempts.csv")
    rows = []
    for (cls, v), g in df.groupby(["attack_class", "variant"], sort=False):
        n, k = len(g), int(g.accepted.sum())
        lo, hi = clopper_pearson(k, n)
        acc = g[g.accepted == 1]
        rows.append(dict(attack_class=cls, variant=v, n=n, accepted=k, rate=k / n, cp95_low=lo, cp95_high=hi,
                         bill_differs_from_honest=int((acc.payer_debit != acc.honest_amount).sum()),
                         debit_minus_honest_fen=int((acc.payer_debit - acc.honest_amount).sum()),
                         quote_payload_agrees=int(((g.quote_payload_reverted == 1) == (g.accepted == 0)).sum()),
                         reasons="; ".join(f"{r} x{c}" for r, c in g[g.accepted == 0].revert_reason.value_counts().items())))
    write(pd.DataFrame(rows), "Tab_T1-03_acceptance",
          "T1-03: accepted duplicate and tampered payments per attack class and variant "
          "(n attempts, exact Clopper-Pearson 95\\% interval)")
    piv = pd.DataFrame(rows).pivot(index="attack_class", columns="variant", values="accepted")
    piv = piv.reindex(index=df.attack_class.unique(), columns=[v for v in ORDER if v in piv.columns]).reset_index()
    write(piv, "Tab_T1-03_accepted_matrix", "T1-03: accepted attempts out of 200 per class and variant")


def t2_01():
    m = pd.read_csv(RAW / "T2-01_matrix.csv")
    piv = m.assign(cell=np.where(m.observed_blocked == 1, "blocked", "ACCEPTED")) \
           .pivot(index="case", columns="variant", values="cell").reindex(columns=ORDER)
    piv = piv.reindex(m.case.unique()).reset_index()
    tot = {"case": "blocked / 16"} | {v: int(m[m.variant == v].observed_blocked.sum()) for v in ORDER}
    pred = {"case": "as predicted"} | {v: int((m[m.variant == v].predicted_blocked
                                               == m[m.variant == v].observed_blocked).sum()) for v in ORDER}
    write(pd.concat([piv, pd.DataFrame([tot, pred])], ignore_index=True), "Tab_T2-01_matrix",
          "T2-01: abuse matrix, 6 variants x 16 cases (one deterministic run per cell)")

    g = pd.read_csv(RAW / "T2-01_gas.csv")
    meta = json.load(open(LOGS / "T2-01_meta.json"))
    reg = g[g.function == "register_session"].set_index(["contract", "sample_id"]).gas_used
    pay = g[g.function == "pay_session"].set_index(["contract", "sample_id"])
    rows = []
    for v in ORDER:
        r = reg.loc[v]; p = pay.loc[v]
        po = p[p.state == "overwrite"].gas_used
        sess = (r + p.gas_used)[p.state == "overwrite"]
        rm, rsd, rlo, rhi = ci95(r); pm, psd, plo, phi = ci95(po); sm, ssd, slo, shi = ci95(sess)
        rows.append(dict(variant=v, sessions=len(r), bills_ok=int(p.bill_ok.sum()),
                         register_mean=rm, register_sd=rsd,
                         pay_known_n=len(po), pay_known_mean=pm, pay_known_sd=psd,
                         pay_new_n=int((p.state == "new").sum()), pay_new_mean=p[p.state == "new"].gas_used.mean(),
                         session_mean=sm, session_sd=ssd, session_ci95_low=slo, session_ci95_high=shi,
                         deploy_gas=meta["deploy_gas"][v], runtime_bytes=meta["runtime_bytes"][v]))
    write(pd.DataFrame(rows), "Tab_T2-01_gas",
          "T2-01: gas per call on 1,000 stratified sessions per variant (session = register + pay to a "
          "recipient that already holds tokens; mean, SD, 95\\% CI)")

    # paired comparison: same session, same state history in every variant
    known = pay[pay.state == "overwrite"].reset_index()
    ok_ids = known.groupby("sample_id").contract.nunique()
    ok_ids = ok_ids[ok_ids == len(ORDER)].index
    sess = {v: (reg.loc[v] + pay.loc[v].gas_used).loc[ok_ids] for v in ORDER}
    rows = []
    for base in ("B", "B2"):
        for v in ORDER:
            if v == base:
                continue
            ratio = sess[v] / sess[base]; diff = sess[v] - sess[base]
            rm, rsd, rlo, rhi = ci95(ratio); dm, dsd, dlo, dhi = ci95(diff)
            rows.append(dict(variant=v, baseline=base, n_pairs=len(ratio), ratio_mean=rm, ratio_ci95_low=rlo,
                             ratio_ci95_high=rhi, ratio_min=ratio.min(), ratio_max=ratio.max(),
                             diff_gas_mean=dm, diff_ci95_low=dlo, diff_ci95_high=dhi,
                             pct_change=100 * (rm - 1), sessions_cheaper=int((diff < 0).sum())))
    write(pd.DataFrame(rows), "Tab_T2-01_paired_ratio",
          "T2-01: per-session gas of each variant relative to B and to B2 (paired by session; 95\\% CI)")


def t5_01():
    g = pd.read_csv(RAW / "T5-01_gas.csv")
    by = ["contract", "function", "state", "stored_sessions"]
    rows = []
    for k, x in g.groupby(by, sort=False):
        m, sd, lo, hi = ci95(x.gas_used)
        est = pd.to_numeric(x.estimated_gas, errors="coerce").iloc[0]
        rows.append(dict(zip(by, k), n=len(x), mean=m, sd=sd, min=x.gas_used.min(), max=x.gas_used.max(),
                         estimated_gas=est, diff_vs_estimate_pct=100 * (m / est - 1) if est == est else np.nan))
    out = pd.DataFrame(rows)
    write(out, "Tab_T5-01_gas", "T5-01: gas per function, variant, recipient state and number of stored sessions")
    sp = []
    for k, x in out.groupby(["contract", "function", "state"], sort=False):
        x = x.sort_values("stored_sessions")
        sp.append(dict(zip(["contract", "function", "state"], k), sizes="/".join(map(str, x.stored_sessions)),
                       mean_smallest=x["mean"].iloc[0], mean_largest=x["mean"].iloc[-1],
                       spread_pct=100 * (x["mean"].max() - x["mean"].min()) / x["mean"].mean()))
    write(pd.DataFrame(sp), "Tab_T5-01_state_spread",
          "T5-01: change of mean gas across 0 / 100 / 1,000 stored sessions (registered bound 0.5\\%)")


if __name__ == "__main__":
    t1_03(); t2_01(); t5_01()
