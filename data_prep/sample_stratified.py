#!/usr/bin/env python3
"""ChargeLedger - stratified replay sample + manifest.

Reads the Jiaxing Charging_Data.csv (GB18030), applies the Week 3 replay-eligibility
rule, and writes:
  * sample_manifest.csv  - the 100-session functional set (Week 3) + a stratified set
  * allocation.csv       - eligible pool size and sample size per (district, month)
  * manifest.json        - source hash, filter rule, seed, counts, library versions

UserID is never read into the output (privacy rule from Week 3).

Usage:
  python3 -I sample_stratified.py --source Charging_Data.csv --outdir out \
      --n 1000 --sepolia 100 --seed 355
"""
import argparse
import hashlib
import json
import platform
import sys
from decimal import Decimal

import numpy as np
import pandas as pd

ELIGIBILITY_RULE = "is_abnormal == 0 AND energy_wh > 0 AND actual_payment_fen >= 0"


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def to_int(series, scale):
    """Exact decimal string -> integer (value * scale), no float arithmetic."""
    def conv(x):
        v = Decimal(x) * scale
        assert v == v.to_integral_value(), f"not exact at scale {scale}: {x}"
        return int(v)
    return series.map(conv)


def allocate(sizes: pd.Series, n: int, min_one: bool) -> pd.Series:
    """Proportional allocation with largest-remainder rounding; optional min of 1 per stratum."""
    total = int(sizes.sum())
    exact = sizes * n / total
    base = np.floor(exact).astype(int)
    if min_one:
        base = np.maximum(base, 1)
    base = np.minimum(base, sizes).astype(int)
    diff = n - int(base.sum())
    if diff > 0:
        order = (exact - np.floor(exact)).sort_values(ascending=False, kind="stable").index
        i = 0
        while diff > 0:
            k = order[i % len(order)]
            if base[k] < sizes[k]:
                base[k] += 1
                diff -= 1
            i += 1
    while diff < 0:
        floor_ = 1 if min_one else 0
        cand = base[base > floor_].sort_values(ascending=False, kind="stable").index[0]
        base[cand] -= 1
        diff += 1
    assert int(base.sum()) == n
    return base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--sepolia", type=int, default=100)
    ap.add_argument("--seed", type=int, default=355)
    a = ap.parse_args()

    raw = pd.read_csv(a.source, encoding="gb18030", dtype=str, keep_default_na=False)
    df = raw.apply(lambda s: s.str.strip(" \t\r\n"))
    assert df.shape == (441077, 24), df.shape  # Week 3 audit value

    df["source_row"] = np.arange(1, len(df) + 1)  # 1-based data row, header excluded
    df["start_dt"] = pd.to_datetime(df["Start Time"], format="%Y-%m-%d %H:%M:%S")
    df["end_dt"] = pd.to_datetime(df["End Time"], format="%Y-%m-%d %H:%M:%S")
    df["energy_wh"] = to_int(df["Transaction power/kwh"], 1000)
    df["gross_fen"] = to_int(df["Transaction Amount/Yuan"], 100)
    df["paid_fen"] = to_int(df["Actual Payment/Yuan"], 100)
    df["abn"] = df["is_abnormal"].astype(int)

    elig = df[(df.abn == 0) & (df.energy_wh > 0) & (df.paid_fen >= 0)].copy()
    assert len(elig) == 350085, len(elig)  # Week 3 audit value

    # 1) Week 3 functional set: first 100 eligible by Start Time, tie-break by source row
    replay = elig.sort_values(["start_dt", "source_row"]).head(100).copy()
    replay["set"] = "replay100"

    # 2) stratified set from the remaining eligible rows (disjoint from replay100)
    pool = elig[~elig.source_row.isin(replay.source_row)].copy()
    pool["month"] = pool["start_dt"].dt.strftime("%Y-%m")
    sizes = pool.groupby(["District Name", "month"]).size()
    n_h = allocate(sizes, a.n, min_one=True)

    rng = np.random.default_rng(a.seed)
    picks = []
    for key in sizes.index:  # sorted, deterministic order
        g = pool[(pool["District Name"] == key[0]) & (pool["month"] == key[1])].sort_values("source_row")
        idx = rng.choice(len(g), size=int(n_h[key]), replace=False)
        picks.append(g.iloc[np.sort(idx)])
    strat = pd.concat(picks).copy()
    strat["set"] = "strat"
    assert len(strat) == a.n and strat.source_row.is_unique

    # 3) Sepolia subset: proportional re-allocation inside the stratified set (no minimum)
    strat["month"] = strat["start_dt"].dt.strftime("%Y-%m")
    s_sizes = strat.groupby(["District Name", "month"]).size()
    n_sep = allocate(s_sizes, a.sepolia, min_one=False)
    rng2 = np.random.default_rng(a.seed + 1)
    sep_rows = []
    for key in s_sizes.index:
        k = int(n_sep[key])
        if k == 0:
            continue
        g = strat[(strat["District Name"] == key[0]) & (strat["month"] == key[1])].sort_values("source_row")
        idx = rng2.choice(len(g), size=k, replace=False)
        sep_rows.extend(g.iloc[np.sort(idx)].source_row.tolist())
    strat["sepolia_subset"] = strat.source_row.isin(sep_rows).astype(int)
    replay["sepolia_subset"] = 0
    assert strat.sepolia_subset.sum() == a.sepolia

    # ids and output
    replay = replay.sort_values(["start_dt", "source_row"])
    strat = strat.sort_values(["start_dt", "source_row"])
    replay["sample_id"] = [f"R{i:03d}" for i in range(1, len(replay) + 1)]
    strat["sample_id"] = [f"S{i:04d}" for i in range(1, len(strat) + 1)]
    out = pd.concat([replay, strat])
    out["month"] = out["start_dt"].dt.strftime("%Y-%m")
    cols = {
        "sample_id": "sample_id", "set": "set", "sepolia_subset": "sepolia_subset",
        "source_row": "source_row", "Charging Post ID": "charging_post_id",
        "District Name": "district", "Location Information": "location",
        "Start Time": "start_time", "End Time": "end_time", "month": "month",
        "energy_wh": "energy_wh", "gross_fen": "historical_gross_fen",
        "paid_fen": "historical_paid_fen", "end_cause": "end_cause",
    }
    m = out[list(cols)].rename(columns=cols)
    import os
    os.makedirs(a.outdir, exist_ok=True)
    m.to_csv(f"{a.outdir}/sample_manifest.csv", index=False, encoding="utf-8", lineterminator="\n")

    alloc = pd.DataFrame({"district": [k[0] for k in sizes.index], "month": [k[1] for k in sizes.index],
                          "eligible_pool": sizes.values, "n_strat": n_h.values})
    sep_counts = strat.groupby(["District Name", "month"]).sepolia_subset.sum()
    alloc["n_sepolia"] = [int(sep_counts.get((d, mo), 0)) for d, mo in zip(alloc.district, alloc.month)]
    alloc.to_csv(f"{a.outdir}/allocation.csv", index=False, lineterminator="\n")

    info = {
        "source_file": a.source.replace("\\", "/").split("/")[-1],
        "source_bytes": int(__import__("os").path.getsize(a.source)),
        "source_sha256": sha256_file(a.source),
        "source_rows": int(len(df)),
        "source_encoding": "gb18030",
        "row_numbering": "1-based data row, header not counted",
        "eligibility_rule": ELIGIBILITY_RULE,
        "eligible_rows": int(len(elig)),
        "replay100": "first 100 eligible sorted by (Start Time, source_row)",
        "strat_definition": "district x calendar month of Start Time, drawn from eligible rows minus replay100",
        "allocation": "proportional, largest remainder, minimum 1 per non-empty stratum",
        "seed": a.seed, "sepolia_seed": a.seed + 1,
        "n_strat": int(a.n), "n_sepolia_subset": int(a.sepolia),
        "n_strata": int(len(sizes)),
        "userid_in_output": False,
        "python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__,
    }
    with open(f"{a.outdir}/manifest.json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(json.dumps(info, indent=2))
    print("strata:", len(sizes), "| per-stratum n: min", int(n_h.min()), "max", int(n_h.max()))
    print("strat by district:", strat["District Name"].value_counts().to_dict())
    print("strat month range:", strat.month.min(), "->", strat.month.max())
    print("sepolia by district:", strat[strat.sepolia_subset == 1]["District Name"].value_counts().to_dict())
    print("overlap replay/strat:", len(set(replay.source_row) & set(strat.source_row)))


if __name__ == "__main__":
    sys.exit(main())
