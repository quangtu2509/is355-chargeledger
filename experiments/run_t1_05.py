#!/usr/bin/env python3
"""T1-05: our bills vs the operator's recorded amounts on all 350,085 eligible sessions (plan docs/T1-05_PLAN.md,
commit b2d5cca, fixed before this runner existed; DEVIATIONS row 28). Off-chain, no blockchain.

The tariff functions of data_prep/tou_reference.py and tou_sensitivity.py are reused unchanged. Pro-rata is
computed with tou_sensitivity.prorata_energy_charge_fen for every session whose interval contains a tariff-period
edge; for the others that function returns the start-time charge by construction (one segment at the start rate),
so it is not called. Crossing = tou_reference.crosses_rate_change, as in T2-02.

    python3 -I run_t1_05.py --source <Charging_Data.csv> --tou <Time-of-use_Price.csv> --support ../data_prep \
        --out ../results --commit <git commit>
Raw files contain counts, sums, histograms and quantiles only; no per-session operator data and no UserID.
"""
import argparse, datetime, hashlib, importlib.util, json, os, platform, sys, time
from decimal import Decimal

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, folder):
    spec = importlib.util.spec_from_file_location(name, os.path.join(folder, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


MIN_WH_RATE = 1_000                          # implied rates only for E >= 1 kWh (plan, quantity 4)
COMPARISONS = {"elec_start": ("op_elec", "elec_start"), "elec_prorata": ("op_elec", "elec_pro"),
               "gross_start": ("op_gross", "gross_start"), "gross_prorata": ("op_gross", "gross_pro")}


def to_fen(s, scale):
    """Exact decimal string -> integer (value * scale)."""
    def conv(x):
        v = Decimal(x) * scale
        assert v == v.to_integral_value(), f"not exact at scale {scale}: {x}"
        return int(v)
    return s.map(conv)


def load(path, want_sha):
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if sha != want_sha:
        sys.exit(f"source SHA-256 {sha} differs from data_prep/manifest.json {want_sha}")
    raw = pd.read_csv(path, encoding="gb18030", dtype=str, keep_default_na=False)
    df = raw.apply(lambda s: s.str.strip(" \t\r\n"))
    assert df.shape == (441077, 24), df.shape
    out = pd.DataFrame({"source_row": np.arange(1, len(df) + 1)})
    out["start"] = pd.to_datetime(df["Start Time"], format="%Y-%m-%d %H:%M:%S")
    out["end"] = pd.to_datetime(df["End Time"], format="%Y-%m-%d %H:%M:%S")
    out["E"] = to_fen(df["Transaction power/kwh"], 1000)
    out["op_elec"] = to_fen(df["Electricity cost/Yuan"], 100)
    out["op_serv"] = to_fen(df["Service charge/Yuan"], 100)
    out["op_gross"] = to_fen(df["Transaction Amount/Yuan"], 100)
    out["op_paid"] = to_fen(df["Actual Payment/Yuan"], 100)
    out["abn"] = df["is_abnormal"].astype(int).values
    out["district"] = df["District Name"].values
    return out, sha                                                   # UserID never leaves this function


def quantiles(x):
    x = np.asarray(x, dtype=float)
    return dict(n=len(x), median=np.median(x), p10=np.quantile(x, .1), p90=np.quantile(x, .9),
                min=x.min(), max=x.max(), mean=x.mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--tou", required=True)
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--commit", required=True)
    a = ap.parse_args()
    t0 = time.time()
    tr, tsens = _load("tou_reference", a.support), _load("tou_sensitivity", a.support)
    want = json.load(open(os.path.join(a.support, "manifest.json")))["source_sha256"]
    df, sha = load(a.source, want)
    el = df[(df.abn == 0) & (df.E > 0) & (df.op_paid >= 0)].copy()
    assert len(el) == 350_085, len(el)
    periods = tr.load_tou(a.tou)

    # our energy charge, start-time rule
    el["minute"] = el.start.dt.hour * 60 + el.start.dt.minute
    rate_of = {m: tr.rate_at(periods, m)[0] for m in range(1440)}
    el["rate"] = el.minute.map(rate_of)
    el["elec_start"] = [tr.energy_charge_fen(int(e), int(r)) for e, r in zip(el.E, el.rate)]

    # sessions whose interval contains a period edge (any day): only these can differ under pro-rata
    edges = sorted({p[0] for p in periods})
    s_min = (el.start - el.start.dt.normalize()).dt.total_seconds() / 60
    dur = (el.end - el.start).dt.total_seconds() / 60
    e_min = s_min + dur
    spans = pd.Series(False, index=el.index)
    for day in range(0, int(np.ceil(dur.max() / 1440)) + 2):
        for edge in edges:
            t = edge + 1440 * day
            spans |= (s_min < t) & (t < e_min)
    spans &= dur > 0
    el["elec_pro"] = el.elec_start
    el["crossing"] = 0
    idx = el.index[spans]
    el.loc[idx, "elec_pro"] = [tsens.prorata_energy_charge_fen(periods, int(e), s, t)
                               for e, s, t in zip(el.E[idx], el.start[idx], el.end[idx])]
    el.loc[idx, "crossing"] = [int(tr.crosses_rate_change(periods, s, t)) for s, t in zip(el.start[idx], el.end[idx])]
    el["gross_start"] = el.elec_start + tr.SERVICE_FEE_FEN
    el["gross_pro"] = el.elec_pro + tr.SERVICE_FEE_FEN
    el["month"] = el.start.dt.strftime("%Y-%m")
    el["tier"] = el.rate

    # code-path check (plan, quantity 6): expected_bills.csv on the 1,100 sample sessions
    eb = pd.read_csv(os.path.join(a.support, "expected_bills.csv"))
    chk = eb.merge(el[["source_row", "elec_start"]], on="source_row", how="left")
    code_path_ok = int((chk.elec_start + tr.SERVICE_FEE_FEN == chk.amount_fen).sum())
    print(f"code-path check: {code_path_ok}/{len(eb)} sample bills equal expected_bills.csv", flush=True)

    os.makedirs(os.path.join(a.out, "raw"), exist_ok=True); os.makedirs(os.path.join(a.out, "logs"), exist_ok=True)
    common = dict(scenario_id="T1-05", git_commit=a.commit, run_date=datetime.date.today().isoformat())

    # groups: counts and sums per (month, district, tier, crossing)
    for name, (op, ours) in COMPARISONS.items():
        d = el[op] - el[ours]
        el[f"d_{name}"] = d
    agg = {"n": ("E", "size"), "energy_wh": ("E", "sum"), "op_elec": ("op_elec", "sum"), "op_serv": ("op_serv", "sum"),
           "op_gross": ("op_gross", "sum"), "op_paid": ("op_paid", "sum"), "elec_start": ("elec_start", "sum"),
           "elec_pro": ("elec_pro", "sum")}
    el["elec_plus_serv_eq_gross"] = (el.op_elec + el.op_serv == el.op_gross).astype(int)
    el["paid_eq_gross"] = (el.op_paid == el.op_gross).astype(int)
    el["paid_lt_gross"] = (el.op_paid < el.op_gross).astype(int)
    el["paid_gt_gross"] = (el.op_paid > el.op_gross).astype(int)
    for c in ("elec_plus_serv_eq_gross", "paid_eq_gross", "paid_lt_gross", "paid_gt_gross"):
        agg[c] = (c, "sum")
    for name in COMPARISONS:
        el[f"exact_{name}"] = (el[f"d_{name}"] == 0).astype(int)
        el[f"within1_{name}"] = (el[f"d_{name}"].abs() <= 1).astype(int)
        agg[f"exact_{name}"] = (f"exact_{name}", "sum")
        agg[f"within1_{name}"] = (f"within1_{name}", "sum")
    groups = el.groupby(["month", "district", "tier", "crossing"]).agg(**agg).reset_index()
    groups.assign(**common).to_csv(os.path.join(a.out, "raw", "T1-05_groups.csv"), index=False)

    # histogram of differences per comparison and crossing flag
    hist = []
    for name in COMPARISONS:
        vc = el.groupby(["crossing", f"d_{name}"]).size()
        hist += [dict(comparison=name, crossing=c, diff_fen=int(v), count=int(n)) for (c, v), n in vc.items()]
    pd.DataFrame(hist).assign(**common).to_csv(os.path.join(a.out, "raw", "T1-05_diffs.csv"), index=False)

    # quantiles of absolute and relative differences per comparison and subset
    summ = []
    subsets = {"all": el, "crossing": el[el.crossing == 1], "non-crossing": el[el.crossing == 0]}
    subsets |= {f"tier {t}": g for t, g in el.groupby("tier")}
    subsets |= {f"district {k}": g for k, g in el.groupby("district")}
    for sname, g in subsets.items():
        for name, (op, ours) in COMPARISONS.items():
            d = g[f"d_{name}"]
            ok = g[ours] > 0
            rel = (g[op][ok] / g[ours][ok] - 1) * 100
            qd, qr = quantiles(d), quantiles(rel)
            summ.append(dict(subset=sname, comparison=name, n=len(g), exact=int((d == 0).sum()),
                             within1=int((d.abs() <= 1).sum()), over1=int((d.abs() > 1).sum()),
                             diff_median=qd["median"], diff_p10=qd["p10"], diff_p90=qd["p90"],
                             rel_median_pct=qr["median"], rel_p10_pct=qr["p10"], rel_p90_pct=qr["p90"],
                             total_ratio_minus1_pct=(g[op].sum() / g[ours].sum() - 1) * 100))
    pd.DataFrame(summ).assign(**common).to_csv(os.path.join(a.out, "raw", "T1-05_summary.csv"), index=False)

    # implied rates (E >= 1 kWh)
    big = el[el.E >= MIN_WH_RATE].copy()
    big["r_elec"] = big.op_elec * 10 / big.E                          # CNY per kWh
    big["r_serv"] = big.op_serv * 10 / big.E
    rates = []
    for by in ("tier", "month", "district", None):
        grouped = [("all", big)] if by is None else list(big.groupby(by))
        for key, g in grouped:
            for comp in ("r_elec", "r_serv"):
                q = quantiles(g[comp]); med = q["median"]
                rates.append(dict(by=by or "all", key=key, component=comp, n=q["n"], median=med, p10=q["p10"],
                                  p90=q["p90"], mean=q["mean"],
                                  share_within_1pct_of_median=float((abs(g[comp] / med - 1) <= 0.01).mean()) if med else np.nan,
                                  published_rate=(int(key) / 10000 if by == "tier" else np.nan)))
    pd.DataFrame(rates).assign(**common).to_csv(os.path.join(a.out, "raw", "T1-05_rates.csv"), index=False)

    # which rule, independent of the price level (plan, quantity 5)
    nc = big[(big.crossing == 0) & (big.elec_start > 0)]
    cr = el[el.crossing == 1]
    rule = []

    def judge(label, k, g):
        ds = (g.op_elec - k * g.elec_start).abs(); dp = (g.op_elec - k * g.elec_pro).abs()
        return dict(scope=label, k=k, n_crossing=len(g), closer_start=int((ds < dp).sum()),
                    closer_prorata=int((dp < ds).sum()), ties=int((ds == dp).sum()),
                    within1_start=int((ds <= 1).sum()), within1_prorata=int((dp <= 1).sum()))
    k = float(np.median(nc.op_elec / nc.elec_start))
    rule.append(judge("global", k, cr))
    for m, g in cr.groupby("month"):
        nm = nc[nc.month == m]
        if len(nm):
            rule.append(judge(f"month {m}", float(np.median(nm.op_elec / nm.elec_start)), g))
    pd.DataFrame(rule).assign(**common).to_csv(os.path.join(a.out, "raw", "T1-05_rule.csv"), index=False)

    meta = {"scenario": "T1-05", "run_date": common["run_date"], "git_commit": a.commit, "command": " ".join(sys.argv),
            "python": platform.python_version(), "os": platform.platform(), "pandas": pd.__version__,
            "source_sha256": sha, "eligible": len(el), "spanning_an_edge": int(spans.sum()),
            "crossing": int(el.crossing.sum()), "code_path_check": f"{code_path_ok}/{len(eb)}", "k_global": k,
            "script_sha256": {f: hashlib.sha256(open(p, "rb").read()).hexdigest() for f, p in
                              {"run_t1_05.py": os.path.abspath(__file__),
                               "tou_reference.py": os.path.join(a.support, "tou_reference.py"),
                               "tou_sensitivity.py": os.path.join(a.support, "tou_sensitivity.py")}.items()},
            "wall_seconds": round(time.time() - t0, 1)}
    json.dump(meta, open(os.path.join(a.out, "logs", "T1-05_meta.json"), "w"), indent=1)
    print(json.dumps({k_: meta[k_] for k_ in ("eligible", "spanning_an_edge", "crossing", "code_path_check",
                                               "k_global", "wall_seconds")}))


if __name__ == "__main__":
    main()
