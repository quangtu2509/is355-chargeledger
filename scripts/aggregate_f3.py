"""F3 (results/DEVIATIONS.md row 27, plan docs/F3_PLAN.md): raw files -> tables. Never edit raw files by hand.

    python3 -I scripts/aggregate_f3.py [results_dir]

  Tab_F3_control      P7: the F2 control of T2-01F3 against the registered F2 rows of T2-01 (per schedule)
  Tab_F3_gas          G1-G3: gas of F3 next to the registered variants, both schedules; paired F3 - F2
  Tab_F3_ratio        F3 per session relative to B, B2, F2, F (paired by session, 95% CI), both schedules
  Tab_T1-03F3         P1: T1-03 attack matrix on F3 (exact Clopper-Pearson 95% interval)
  Tab_F3_matrix       P2: 16-case abuse matrix of F3 and of the F2 control, both schedules
  Tab_T1-04           P4-P6: register inputs that differ from the hashed record, per class and variant
Same methods as aggregate_h3_h4.py: session = register + pay to a recipient that already holds tokens.
Skips quietly when the F3 raw files are absent.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results"
RAW, TAB, LOGS = ROOT / "raw", ROOT / "tables", ROOT / "logs"
SCHED = {"anvil 1.5.1 (planned)": "", "Amsterdam (anvil 1.10.1)": "_amsterdam"}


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
    sd = x.std(ddof=1)
    h = stats.t.ppf(0.975, n - 1) * sd / np.sqrt(n)
    return m, sd, m - h, m + h


def sessions(g):
    """per-session gas (register + pay to a known recipient), indexed by (contract, sample_id)"""
    reg = g[g.function == "register_session"].set_index(["contract", "sample_id"]).gas_used
    pay = g[g.function == "pay_session"].set_index(["contract", "sample_id"])
    known = pay[pay.state == "overwrite"].index
    return reg, pay, (reg + pay.gas_used).loc[known]


def gas():
    ctrl, rows, ratios = [], [], []
    for label, sfx in SCHED.items():
        f3f = RAW / f"T2-01F3_gas{sfx}.csv"
        if not f3f.exists():
            continue
        new = pd.read_csv(f3f)
        old = pd.read_csv(RAW / f"T2-01_gas{sfx}.csv")
        meta_new = json.load(open(LOGS / f"T2-01F3{sfx}_meta.json"))
        meta_old = json.load(open(LOGS / f"T2-01{sfx}_meta.json"))
        # P7: the F2 control reproduces the registered F2 rows call by call
        k = ["sample_id", "function", "state", "gas_used", "bill_ok"]
        a = new[new.contract == "F2"][k].reset_index(drop=True)
        b = old[old.contract == "F2"][k].reset_index(drop=True)
        same = int((a == b).all(axis=1).sum()) if len(a) == len(b) else 0
        ctrl.append(dict(schedule=label, f2_rows_new=len(a), f2_rows_registered=len(b), rows_identical=same,
                         deploy_gas_new=meta_new["deploy_gas"]["F2"], deploy_gas_registered=meta_old["deploy_gas"]["F2"]))
        both = pd.concat([old, new[new.contract == "F3"]], ignore_index=True)
        reg, pay, sess = sessions(both)
        for v in ["B", "G", "F2", "F3", "B2", "H", "F"]:
            if v not in reg.index.get_level_values(0):
                continue
            p = pay.loc[v]
            m = meta_new if v == "F3" else meta_old
            rows.append(dict(schedule=label, variant=v, sessions=len(reg.loc[v]), bills_ok=int(p.bill_ok.sum()),
                             register_mean=reg.loc[v].mean(), pay_known_n=int((p.state == "overwrite").sum()),
                             pay_known_mean=p[p.state == "overwrite"].gas_used.mean(),
                             pay_new_mean=p[p.state == "new"].gas_used.mean(), session_mean=sess.loc[v].mean(),
                             deploy_gas=m["deploy_gas"][v], runtime_bytes=m["runtime_bytes"][v]))
        ids = sess.loc["F3"].index
        for base_v in ["B", "B2", "F2", "F"]:
            s3 = sess.loc["F3"].loc[ids]; sb = sess.loc[base_v].loc[ids]
            ratio, diff = s3 / sb, s3 - sb
            rm, _, rlo, rhi = ci95(ratio); dm, _, dlo, dhi = ci95(diff)
            r3 = reg.loc["F3"].loc[ids] - reg.loc[base_v].loc[ids]
            p3 = pay.loc["F3"].gas_used.loc[ids] - pay.loc[base_v].gas_used.loc[ids]
            ratios.append(dict(schedule=label, variant="F3", baseline=base_v, n_pairs=len(ids), ratio_mean=rm,
                               ratio_ci95_low=rlo, ratio_ci95_high=rhi, diff_session_mean=dm, diff_session_min=diff.min(),
                               diff_session_max=diff.max(), diff_register_mean=r3.mean(), diff_register_min=r3.min(),
                               diff_register_max=r3.max(), diff_pay_mean=p3.mean(), diff_pay_min=p3.min(),
                               diff_pay_max=p3.max(), sessions_cheaper=int((diff < 0).sum())))
    if not ctrl:
        return
    write(pd.DataFrame(ctrl), "Tab_F3_control",
          "F3, P7: the F2 control of T2-01F3 against the registered F2 rows of T2-01 (identical rows of 2,000)")
    write(pd.DataFrame(rows), "Tab_F3_gas",
          "F3: gas per call on 1,000 stratified sessions next to the registered variants (session = register + "
          "pay to a recipient that already holds tokens)")
    write(pd.DataFrame(ratios), "Tab_F3_ratio",
          "F3: per-session gas relative to B, B2, F2 and F, paired by session (95\\% CI); differences in gas")


def matrix():
    out = []
    for label, sfx in SCHED.items():
        f = RAW / f"T2-01F3_matrix{sfx}.csv"
        if not f.exists():
            continue
        m = pd.read_csv(f)
        for v, g in m.groupby("variant", sort=False):
            out.append(dict(schedule=label, variant=v, cases=len(g), blocked=int(g.observed_blocked.sum()),
                            as_predicted=int((g.observed_blocked == g.predicted_blocked).sum()),
                            accepted_cases="; ".join(g[g.observed_blocked == 0].case) or "none"))
    if out:
        write(pd.DataFrame(out), "Tab_F3_matrix", "F3, P2: 16-case abuse matrix of F3 and of the F2 control")


def t1_03f3():
    f = RAW / "T1-03F3_attempts.csv"
    if not f.exists():
        return
    df = pd.read_csv(f)
    rows = []
    for cls, g in df.groupby("attack_class", sort=False):
        n, k = len(g), int(g.accepted.sum())
        lo, hi = clopper_pearson(k, n)
        rows.append(dict(attack_class=cls, variant="F3", n=n, accepted=k, cp95_low=lo, cp95_high=hi,
                         quote_payload_agrees=int(((g.quote_payload_reverted == 1) == (g.accepted == 0)).sum()),
                         reasons="; ".join(f"{r} x{c}" for r, c in g[g.accepted == 0].revert_reason.value_counts().items())))
    write(pd.DataFrame(rows), "Tab_T1-03F3", "F3, P1: T1-03 attack matrix on F3 (n attempts, exact 95\\% interval)")


def t1_04():
    f = RAW / "T1-04_attempts.csv"
    if not f.exists():
        return
    df = pd.read_csv(f)
    df["revert_reason"] = df.revert_reason.fillna("")
    df["predicted_reason"] = df.predicted_reason.fillna("")
    rows = []
    for (cls, v), g in df.groupby(["attack_class", "variant"], sort=False):
        n, k = len(g), int(g.accepted.sum())
        lo, hi = clopper_pearson(k, n)
        acc = g[g.accepted == 1]
        rows.append(dict(attack_class=cls, variant=v, n=n, accepted=k, cp95_low=lo, cp95_high=hi,
                         as_predicted=int(((g.accepted == g.predicted_accepted)
                                           & (g.revert_reason == g.predicted_reason)).sum()),
                         bill_differs=int((acc.payer_debit != acc.honest_amount).sum()),
                         lower=int((acc.payer_debit < acc.honest_amount).sum()),
                         higher=int((acc.payer_debit > acc.honest_amount).sum()),
                         impact_fen=int(acc.impact_fen.sum()),
                         impact_min_fen=int(acc.impact_fen.min()) if k else 0,
                         impact_max_fen=int(acc.impact_fen.max()) if k else 0,
                         debit_equals_f2_prediction=int((acc.payer_debit == acc.predicted_f2_amount).sum()),
                         event_energy_differs=int((g.event_energy_wh != g.true_energy_wh).sum()),
                         rate_differs=int((g.registered_rate != g.true_rate).sum()),
                         reasons="; ".join(f"{r} x{c}" for r, c in g[g.accepted == 0].revert_reason.value_counts().items())))
    write(pd.DataFrame(rows), "Tab_T1-04",
          "T1-04: the operator registers a start minute (other tier) or an energy that differs from the hashed "
          "record; the payer pays the true record (n attempts, exact 95\\% interval; impact = debit - true bill, fen)")


if __name__ == "__main__":
    gas(); matrix(); t1_03f3(); t1_04()
