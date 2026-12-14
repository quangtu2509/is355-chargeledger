"""Supplementary analysis (results/DEVIATIONS.md row 20): the gas runs again under the Amsterdam gas schedule that
Sepolia runs (anvil 1.10.1 --hardfork amsterdam), next to the registered runs (anvil 1.5.1, default schedule).
The registered tables are not changed; every table here shows both schedules side by side.

    python3 -I scripts/aggregate_amsterdam.py [results_dir]

Same methods as aggregate_h3_h4.py / aggregate_packing.py: session = register + pay to a recipient that already
holds tokens (pay state "overwrite"); variant comparisons are per-session paired ratios with t-based 95% CIs.
  Tab_T2-01_gas_amsterdam             gas per variant under both schedules
  Tab_T2-01_paired_ratio_amsterdam    ratio of each variant to B and to B2 under both schedules
  Tab_T2-01_matrix_amsterdam          abuse matrix outcome under both schedules (logic check)
  Tab_T5-01_state_spread_amsterdam    gas change across 0 / 100 / 1,000 stored sessions (registered bound 0.5%)
  Tab_T2-01P_ratio_amsterdam          packed vs unpacked saving under both schedules
  Tab_T5-02_gas_amsterdam             Sepolia gas vs Anvil under both schedules, paired by session
  Fig_T2-01_ratio_amsterdam           ratio to B per variant, both schedules
Skips quietly when the _amsterdam raw files are absent.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paper_style import COLORS, MARKERS, save, setup  # noqa: E402

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results"
RAW, TAB, FIG, LOGS = ROOT / "raw", ROOT / "tables", ROOT / "figures", ROOT / "logs"
ORDER = ["B", "H", "G", "F", "B2", "F2"]
SCHED = {"registered": "", "amsterdam": "_amsterdam"}     # file suffix per schedule
LABEL = {"registered": "planned (anvil 1.5.1, default)", "amsterdam": "Amsterdam (anvil 1.10.1)"}
FIG_ORDER = ["B", "G", "B2", "H", "F2", "F"]   # figure only: the order of the variants table in the report (row 30)


def write(df, stem, caption):
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / f"{stem}.csv", index=False)
    with open(TAB / f"{stem}.tex", "w", encoding="utf-8") as f:
        f.write(df.to_latex(index=False, float_format="%.4g", caption=caption, label=f"tab:{stem}", na_rep="--",
                            escape=True))
    print(f"wrote {stem}.csv/.tex ({len(df)} rows)")


def ci95(x):
    x = np.asarray(x, dtype=float)
    n, m = len(x), x.mean()
    if n < 2:
        return m, np.nan, np.nan, np.nan
    sd = x.std(ddof=1)
    h = stats.t.ppf(0.975, n - 1) * sd / np.sqrt(n)
    return m, sd, m - h, m + h


def per_session(df):
    """(contract, sample_id) -> register, pay (known recipient), session; as in aggregate_packing.py."""
    reg = df[df.function == "register_session"].set_index(["contract", "sample_id"]).gas_used.rename("register")
    pay = df[(df.function == "pay_session") & (df.state == "overwrite")]
    pay = pay.set_index(["contract", "sample_id"]).gas_used.rename("pay")
    s = pd.concat([reg, pay], axis=1, join="inner")
    s["session"] = s.register + s.pay
    return s


def t2_01():
    g = {k: pd.read_csv(RAW / f"T2-01_gas{sfx}.csv") for k, sfx in SCHED.items()}
    meta = {k: json.load(open(LOGS / f"T2-01{sfx}_meta.json")) for k, sfx in SCHED.items()}
    s = {k: per_session(d) for k, d in g.items()}
    rows = []
    for v in ORDER:
        r = dict(variant=v)
        for k in SCHED:
            a = s[k].loc[v]
            bills = g[k][(g[k].contract == v) & (g[k].function == "pay_session")]
            r |= {f"bills_ok_{k}": int(bills.bill_ok.sum()), f"sessions_{k}": len(bills),
                  f"register_{k}": a.register.mean(), f"pay_known_{k}": a.pay.mean(), f"session_{k}": a.session.mean(),
                  f"deploy_gas_{k}": meta[k]["deploy_gas"][v]}
        r["session_factor"] = r["session_amsterdam"] / r["session_registered"]
        rows.append(r)
    write(pd.DataFrame(rows), "Tab_T2-01_gas_amsterdam",
          "T2-01 under two gas schedules: mean gas per call and per session (register + pay, known recipient), "
          "1,000 stratified sessions per variant; Amsterdam = the schedule Sepolia runs")

    # paired ratios, the registered method, per schedule
    ratios, out = {}, []
    for k in SCHED:
        ss = s[k].reset_index()
        ok = ss.groupby("sample_id").contract.nunique()
        ok = ok[ok == len(ORDER)].index
        sess = {v: s[k].loc[v].session.loc[ok] for v in ORDER}
        for base in ("B", "B2"):
            for v in ORDER:
                if v != base:
                    ratios[(k, v, base)] = (sess[v] / sess[base], sess[v] - sess[base])
    for base in ("B", "B2"):
        for v in ORDER:
            if v == base:
                continue
            r = dict(variant=v, baseline=base)
            for k in SCHED:
                ratio, diff = ratios[(k, v, base)]
                m, _, lo, hi = ci95(ratio)
                r |= {f"n_{k}": len(ratio), f"ratio_{k}": m, f"ci95_low_{k}": lo, f"ci95_high_{k}": hi,
                      f"cheaper_{k}": int((diff < 0).sum())}
            r["ratio_change"] = r["ratio_amsterdam"] - r["ratio_registered"]
            out.append(r)
    write(pd.DataFrame(out), "Tab_T2-01_paired_ratio_amsterdam",
          "T2-01: per-session gas of each variant relative to B and B2 under the registered and the Amsterdam gas "
          "schedule (paired by session; t-based 95\\% CI)")

    m = {k: pd.read_csv(RAW / f"T2-01_matrix{sfx}.csv") for k, sfx in SCHED.items()}
    j = m["registered"].merge(m["amsterdam"], on=["variant", "case"], suffixes=("_r", "_a"))
    mt = pd.DataFrame([dict(variant=v, cases=len(x), blocked_registered=int(x.observed_blocked_r.sum()),
                            blocked_amsterdam=int(x.observed_blocked_a.sum()),
                            same_outcome=int((x.observed_blocked_r == x.observed_blocked_a).sum()),
                            same_revert_reason=int((x.outcome_r == x.outcome_a).sum()))
                       for v, x in j.groupby("variant", sort=False)]).set_index("variant").loc[ORDER].reset_index()
    write(mt, "Tab_T2-01_matrix_amsterdam", "T2-01 abuse matrix (16 cases) under both gas schedules")
    return out


def t5_01():
    rows = []
    for k, sfx in SCHED.items():
        g = pd.read_csv(RAW / f"T5-01_gas{sfx}.csv")
        mean = g.groupby(["contract", "function", "state", "stored_sessions"]).gas_used.mean().reset_index()
        for key, x in mean.groupby(["contract", "function", "state"], sort=False):
            rows.append(dict(zip(["contract", "function", "state"], key), schedule=k,
                             sizes="/".join(map(str, sorted(x.stored_sessions))),
                             mean_smallest=x.sort_values("stored_sessions").gas_used.iloc[0],
                             mean_largest=x.sort_values("stored_sessions").gas_used.iloc[-1],
                             spread_pct=100 * (x.gas_used.max() - x.gas_used.min()) / x.gas_used.mean()))
    d = pd.DataFrame(rows)
    w = d.pivot_table(index=["contract", "function", "state"], columns="schedule",
                      values=["mean_smallest", "spread_pct"], aggfunc="first")
    w.columns = [f"{a}_{b}" for a, b in w.columns]
    w = w.reset_index()
    w["within_0.5pct_amsterdam"] = (w["spread_pct_amsterdam"] <= 0.5).astype(int)
    write(w, "Tab_T5-01_state_spread_amsterdam",
          "T5-01: change of mean gas across 0 / 100 / 1,000 stored sessions under both gas schedules "
          "(registered bound 0.5\\%)")


def t2_01p():
    rows = []
    for k, sfx in SCHED.items():
        sp = per_session(pd.read_csv(RAW / f"T2-01P_gas{sfx}.csv"))
        su = per_session(pd.read_csv(RAW / f"T2-01_gas{sfx}.csv"))
        j = sp.join(su.add_suffix("_unpacked"), how="inner")
        for v in ORDER:
            a = j.loc[v]
            rows.append(dict(variant=v, schedule=k, pairs=len(a), session_unpacked=a.session_unpacked.mean(),
                             session_packed=a.session.mean(),
                             saving_pct=100 * (1 - (a.session / a.session_unpacked).mean())))
    d = pd.DataFrame(rows)
    w = d.pivot(index="variant", columns="schedule", values=["session_unpacked", "session_packed", "saving_pct"])
    w.columns = [f"{a}_{b}" for a, b in w.columns]
    write(w.loc[ORDER].reset_index(), "Tab_T2-01P_ratio_amsterdam",
          "Packed vs unpacked layout: gas per session and saving under both gas schedules (paired by session)")


def t5_02():
    sep = pd.read_csv(RAW / "T5-02_latency.csv")
    if "valid" in sep.columns:
        sep = sep[sep.valid.fillna(1).astype(int) == 1]
    sep = sep[sep.status == "success"]
    anv = {"registered": pd.read_csv(RAW / "T5-02_anvil_gas.csv"),
           "amsterdam": pd.read_csv(RAW / "T5-02_anvil_amsterdam_gas.csv")}
    rows = []
    fns = ["deploy_token", "deploy_ledger", "set_operator", "mint", "approve", "register_session", "pay_session"]
    for f in fns:
        s = sep[sep.function == f]
        r = dict(function=f, sepolia_n=len(s), sepolia_gas_mean=s.gas_used.mean())
        for k, a in anv.items():
            a = a[(a.status == "success") & (a.function == f)]
            if f in ("register_session", "pay_session"):
                j = pd.concat([s.set_index("sample_id").gas_used.rename("s"),
                               a.set_index("sample_id").gas_used.rename("a")], axis=1, join="inner")
            else:
                j = pd.DataFrame({"s": [s.gas_used.mean()], "a": [a.gas_used.mean()]})
            dif = 100 * (j.a / j.s - 1)
            r |= {f"anvil_{k}_gas_mean": j.a.mean(), f"diff_pct_mean_{k}": dif.mean(),
                  f"diff_pct_max_abs_{k}": dif.abs().max(), f"pairs_{k}": len(j)}
        rows.append(r)
    write(pd.DataFrame(rows), "Tab_T5-02_gas_amsterdam",
          "T5-02: gas on Sepolia vs the same calls on Anvil with the registered and with the Amsterdam schedule "
          "(register and pay paired by session; difference = Anvil / Sepolia - 1)")


def fig(out):
    fig, ax = setup(2.2, height_ratio=0.82)
    vs = [v for v in FIG_ORDER if v != "B"]
    x = np.arange(len(vs))
    for i, k in enumerate(SCHED):
        rr = [next(r for r in out if r["variant"] == v and r["baseline"] == "B") for v in vs]
        m = np.array([r[f"ratio_{k}"] for r in rr])
        lo = m - np.array([r[f"ci95_low_{k}"] for r in rr]); hi = np.array([r[f"ci95_high_{k}"] for r in rr]) - m
        ax.errorbar(x + (i - 0.5) * 0.22, m, yerr=[lo, hi], fmt=MARKERS[i], color=COLORS[i], ms=4, capsize=2,
                    lw=0.8, label=LABEL[k])
        for xi, mi in zip(x + (i - 0.5) * 0.22, m):
            ax.annotate(f"{mi:.2f}", (xi, mi), textcoords="offset points", xytext=(0, 5), ha="center", fontsize=7,
                        color=COLORS[i])
    ax.axhline(1, color="#9CA3AF", lw=0.6, ls=":")
    fx = vs.index("F")                                   # registered H4 band for F/B (Week 4, RQ4)
    ax.fill_between([fx - 0.4, fx + 0.4], 1.45, 1.60, color="#D1D5DB", alpha=0.6, lw=0, zorder=0)
    ax.text(fx, 1.435, "H4 band\n1.45-1.60", ha="center", va="top", fontsize=7, color="#6B7280")
    ax.set_ylim(0.95, 2.25)
    ax.set_xticks(x); ax.set_xticklabels(vs)
    ax.set_xlabel("Variant"); ax.set_ylabel("Gas per session relative to B")
    ax.legend(loc="upper left", fontsize=7, frameon=False)
    save(fig, "Fig_T2-01_ratio_amsterdam", FIG)


if __name__ == "__main__":
    if not (RAW / "T2-01_gas_amsterdam.csv").exists():
        print("aggregate_amsterdam: no _amsterdam raw files; supplementary runs not done yet, skipped")
        sys.exit(0)
    out = t2_01()
    fig(out)
    if all((RAW / f"T5-01_gas{x}.csv").exists() for x in SCHED.values()):
        t5_01()
    if all((RAW / f"T2-01P_gas{x}.csv").exists() for x in SCHED.values()):
        t2_01p()
    if all((RAW / f).exists() for f in ("T5-02_latency.csv", "T5-02_anvil_gas.csv", "T5-02_anvil_amsterdam_gas.csv")):
        t5_02()
