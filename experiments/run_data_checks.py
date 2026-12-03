#!/usr/bin/env python3
"""Off-chain scenarios on the real Jiaxing data (no blockchain):

  T1-02 = data-quality check C1 (formerly H2; results/DEVIATIONS.md row 9)
          the 1,000-session stratified sample vs the eligible population: KS distance of energy, tariff-tier
          shares by start minute, strata and posts covered. Seed 355 (the sample used in every run) plus 30
          other seeds (356-385) to show the spread of D; replay100 reported as context only.
  T2-02 = sensitivity of H6: start-time tier (on-chain rule) vs pro-rata billing by duration, on the 1,000
          stratified sessions; 1,000 bootstrap resamples within district x month strata for the CI of the total.

    python3 -I run_data_checks.py --source <Charging_Data.csv> --tou <Time-of-use_Price.csv> \
        --support ../data_prep --out ../results --commit <git commit of the code>

Raw files (long format, one row per observation): results/raw/T1-02_draws.csv, T2-02_sessions.csv,
T2-02_bootstrap.csv. UserID is never read into an output. The source file hash is checked against
data_prep/manifest.json before anything is computed.
"""
import argparse, datetime, importlib.util, json, os, platform, sys, time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DP = os.path.join(HERE, "..", "data_prep")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(DP, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


ss, tr, tsens = _load("sample_stratified"), _load("tou_reference"), _load("tou_sensitivity")
C1_SEEDS = [355] + list(range(356, 386))      # 1 + 30 other seeds
BOOT_SEED, N_BOOT = 2202, 1000                 # bootstrap seed was not registered in Week 4 (DEVIATIONS row 11)
KS_BOUND, TIER_BOUND_PTS = 0.043, 3.0          # Week 4 Table 5: 1.36 / sqrt(1000) = 0.043


def load_source(path):
    raw = pd.read_csv(path, encoding="gb18030", dtype=str, keep_default_na=False)
    df = raw.apply(lambda s: s.str.strip(" \t\r\n"))
    assert df.shape == (441077, 24), df.shape
    df["source_row"] = np.arange(1, len(df) + 1)
    df["start_dt"] = pd.to_datetime(df["Start Time"], format="%Y-%m-%d %H:%M:%S")
    df["end_dt"] = pd.to_datetime(df["End Time"], format="%Y-%m-%d %H:%M:%S")
    df["energy_wh"] = ss.to_int(df["Transaction power/kwh"], 1000)
    df["paid_fen"] = ss.to_int(df["Actual Payment/Yuan"], 100)
    df["abn"] = df["is_abnormal"].astype(int)
    df["month"] = df["start_dt"].dt.strftime("%Y-%m")
    df["minute"] = df.start_dt.dt.hour * 60 + df.start_dt.dt.minute
    return df[["source_row", "start_dt", "end_dt", "energy_wh", "paid_fen", "abn", "month", "minute",
               "District Name", "Charging Post ID"]]            # UserID dropped here


def ks_d(a, b):
    a, b = np.sort(np.asarray(a)), np.sort(np.asarray(b))
    x = np.union1d(a, b)
    return float(np.abs(np.searchsorted(a, x, "right") / len(a) - np.searchsorted(b, x, "right") / len(b)).max())


def draw(groups, keys, n_h, seed):
    """Same procedure as sample_stratified.py (stratum order, rng calls), groups pre-split for speed."""
    rng = np.random.default_rng(seed)
    picks = []
    for k in keys:
        g = groups[k]
        idx = rng.choice(len(g), size=int(n_h[k]), replace=False)
        picks.append(g.iloc[np.sort(idx)])
    return pd.concat(picks)


def c1(elig, pool, man, tier_of, common):
    sizes = pool.groupby(["District Name", "month"]).size()
    n_h = ss.allocate(sizes, 1000, min_one=True)
    groups = {k: g.sort_values("source_row") for k, g in pool.groupby(["District Name", "month"])}
    pop_tier = elig.minute.map(tier_of).value_counts(normalize=True)
    n_strata, n_posts = len(sizes), elig["Charging Post ID"].nunique()

    def metrics(s):
        sh = s.minute.map(tier_of).value_counts(normalize=True)
        d = {f"tier_share_diff_pts_{t}": 100 * (sh.get(r, 0) - pop_tier[r]) for t, r in
             (("offpeak", 3784), ("normal", 9014), ("sharp", 12064))}
        return {"ks_d_energy": ks_d(s.energy_wh, elig.energy_wh), **d,
                "tier_share_maxabs_pts": max(abs(v) for v in d.values()),
                "strata_covered": s.groupby(["District Name", "month"]).ngroups,
                "posts_covered": s["Charging Post ID"].nunique(), "n": len(s)}

    rows = []
    strat_rows = set(man[man.set == "strat"].source_row)
    for seed in C1_SEEDS:
        s = draw(groups, sizes.index, n_h, seed)
        if seed == 355:
            assert set(s.source_row) == strat_rows, "seed 355 does not reproduce sample_manifest.csv"
        for k, v in metrics(s).items():
            rows.append(dict(method="stratified", seed=seed, metric=k, value=v))
    rep = elig[elig.source_row.isin(man[man.set == "replay100"].source_row)]
    assert len(rep) == 100
    for k, v in metrics(rep).items():
        rows.append(dict(method="replay100", seed="", metric=k, value=v))
    out = pd.DataFrame(rows)
    out.insert(0, "scenario_id", "T1-02"); out.insert(1, "hypothesis", "C1")
    out["config_id"] = "C1-strat-n1000"; out["fold"] = ""; out["dataset"] = "Jiaxing Charging_Data.csv (eligible)"
    out["split"] = f"population n={len(elig)}; strata={n_strata}; posts={n_posts}"
    for k, v in common.items():
        out[k] = v
    main = out[(out.method == "stratified") & (out.seed == 355)].set_index("metric").value
    print(f"C1 seed 355: D={main.ks_d_energy:.4f} (bound {KS_BOUND}); max tier diff {main.tier_share_maxabs_pts:.2f} pts; "
          f"strata {int(main.strata_covered)}/{n_strata}; posts {int(main.posts_covered)}/{n_posts}")
    d = out[(out.method == "stratified") & (out.metric == "ks_d_energy")].value
    print(f"C1 31 seeds: D min {d.min():.4f} median {d.median():.4f} max {d.max():.4f}; "
          f"seeds over bound {(d > KS_BOUND).sum()}")
    return out


def t2_02(src, man, periods, common):
    strat = man[man.set == "strat"]
    rows = []
    for _, m in strat.iterrows():
        s = src.loc[int(m.source_row)]
        st, en, e = s.start_dt, s.end_dt, int(m.energy_wh)
        assert e == int(s.energy_wh)
        rate = tr.rate_at(periods, st.hour * 60 + st.minute)[0]
        a_start = tr.energy_charge_fen(e, rate)
        a_pro = tsens.prorata_energy_charge_fen(periods, e, st, en)
        rows.append(dict(scenario_id="T2-02", hypothesis="H6", sample_id=m.sample_id, district=m.district,
                         month=m.month, duration_min=round((en - st).total_seconds() / 60, 1), energy_wh=e,
                         start_rate=rate, crosses_rate_change=int(tr.crosses_rate_change(periods, st, en)),
                         energy_charge_start_fen=a_start, energy_charge_prorata_fen=a_pro,
                         gross_start_fen=a_start + tr.SERVICE_FEE_FEN, gross_prorata_fen=a_pro + tr.SERVICE_FEE_FEN,
                         diff_fen=a_start - a_pro, **common))
    d = pd.DataFrame(rows)
    d["rel_diff_gross_pct"] = (d.gross_start_fen - d.gross_prorata_fen) / d.gross_prorata_fen * 100

    # stratified bootstrap of the totals (resample sessions with replacement inside each district x month stratum)
    rng = np.random.default_rng(BOOT_SEED)
    gs, gp = d.gross_start_fen.to_numpy(), d.gross_prorata_fen.to_numpy()
    es, ep = d.energy_charge_start_fen.to_numpy(), d.energy_charge_prorata_fen.to_numpy()
    cr = d.crosses_rate_change.to_numpy()
    strata = [ix.to_numpy() for _, ix in d.groupby(["district", "month"]).groups.items()]
    boot = []
    for b in range(N_BOOT):
        idx = np.concatenate([rng.choice(ix, size=len(ix), replace=True) for ix in strata])
        boot.append(dict(scenario_id="T2-02", hypothesis="H6", replicate=b + 1, seed=BOOT_SEED,
                         total_gross_diff_pct=100 * (gs[idx].sum() / gp[idx].sum() - 1),
                         total_energy_charge_diff_pct=100 * (es[idx].sum() / ep[idx].sum() - 1),
                         crossing_share=cr[idx].mean(), **common))
    boot = pd.DataFrame(boot)
    tot = 100 * (d.gross_start_fen.sum() / d.gross_prorata_fen.sum() - 1)
    lo, hi = np.percentile(boot.total_gross_diff_pct, [2.5, 97.5])
    print(f"T2-02: total gross diff {tot:+.2f}% (bootstrap 95% CI [{lo:+.2f}; {hi:+.2f}]); crossing share "
          f"{d.crosses_rate_change.mean():.3f}; non-crossing sessions with |diff|>1 fen: "
          f"{int((d[d.crosses_rate_change == 0].diff_fen.abs() > 1).sum())}")
    old = pd.read_csv(os.path.join(DP, "sensitivity_start_vs_prorata.csv"))
    old = old[old.set == "strat"].set_index("sample_id")
    same = (old.loc[d.sample_id, "diff_fen"].to_numpy() == d.diff_fen.to_numpy()).all()
    print("T2-02: per-session differences equal the Week 4 pilot file:", bool(same))
    return d, boot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--tou", required=True)
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--commit", required=True)
    a = ap.parse_args()
    for sub in ("raw", "logs"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    info = json.load(open(os.path.join(a.support, "manifest.json")))
    t0 = time.time()
    src_sha = ss.sha256_file(a.source)
    assert src_sha == info["source_sha256"], "source file hash differs from data_prep/manifest.json: abort"
    periods = tr.load_tou(a.tou)
    tr.selftest(periods)
    rate_by_minute = [tr.rate_at(periods, m)[0] for m in range(1440)]
    man = pd.read_csv(os.path.join(a.support, "sample_manifest.csv"), dtype={"charging_post_id": str})

    df = load_source(a.source)
    elig = df[(df.abn == 0) & (df.energy_wh > 0) & (df.paid_fen >= 0)].copy()
    assert len(elig) == 350085, len(elig)
    replay = elig.sort_values(["start_dt", "source_row"]).head(100)
    assert set(replay.source_row) == set(man[man.set == "replay100"].source_row)
    pool = elig[~elig.source_row.isin(replay.source_row)]

    run_date = datetime.date.today().isoformat()
    common = dict(git_commit=a.commit, run_date=run_date, machine=platform.node())
    c1_rows = c1(elig, pool, man, rate_by_minute.__getitem__, common)
    sess, boot = t2_02(df.set_index("source_row"), man, periods, common)

    outs = {"T1-02_draws.csv": c1_rows, "T2-02_sessions.csv": sess, "T2-02_bootstrap.csv": boot}
    for name, d in outs.items():
        d.to_csv(os.path.join(a.out, "raw", name), index=False)
    meta = {"scenarios": ["T1-02", "T2-02"], "run_date": run_date, "git_commit": a.commit,
            "command": " ".join(sys.argv), "python": platform.python_version(), "os": platform.platform(),
            "pandas": pd.__version__, "numpy": np.__version__, "source_sha256_checked": src_sha,
            "c1_seeds": C1_SEEDS, "bootstrap_seed": BOOT_SEED, "bootstrap_replicates": N_BOOT,
            "code_sha256": {f: ss.sha256_file(p) for f, p in
                            (("run_data_checks.py", os.path.abspath(__file__)),
                             ("sample_stratified.py", os.path.join(DP, "sample_stratified.py")),
                             ("tou_reference.py", os.path.join(DP, "tou_reference.py")),
                             ("tou_sensitivity.py", os.path.join(DP, "tou_sensitivity.py")))},
            "rows": {k: len(v) for k, v in outs.items()}, "wall_seconds": round(time.time() - t0, 1)}
    json.dump(meta, open(os.path.join(a.out, "logs", "T1-02_T2-02_meta.json"), "w"), indent=1)
    print(json.dumps({k: meta[k] for k in ("rows", "wall_seconds")}))


if __name__ == "__main__":
    main()
