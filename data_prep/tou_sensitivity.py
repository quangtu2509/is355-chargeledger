#!/usr/bin/env python3
"""ChargeLedger - sensitivity (T2): start-time tariff rule vs pro-rata-by-duration rule.

Main (on-chain) rule : whole session billed at the rate of its START time.
Sensitivity (off-chain): energy split over the session's duration across tariff periods
                         (assumes constant charging power - the dataset has no power curve),
                         each part billed at its period's rate.
Both use the same integer rate table (1e-4 CNY/kWh); only the energy charge differs
(service fee 20 fen and discount are identical, so they cancel in comparisons of energy charge).

Usage:
  python3 -I tou_sensitivity.py --source Charging_Data.csv --tou Time-of-use_Price.csv \
      --manifest sample_manifest.csv --out sensitivity_start_vs_prorata.csv
"""
import argparse
from decimal import Decimal, ROUND_HALF_UP

import numpy as np
import pandas as pd

import importlib.util, os
_spec = importlib.util.spec_from_file_location("tou_reference", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tou_reference.py"))
tr = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(tr)


def prorata_energy_charge_fen(periods, e_wh, start, end):
    """Split e_wh over [start, end] by seconds in each tariff period; billed per segment."""
    total = (end - start).total_seconds()
    if total <= 0:
        rate = tr.rate_at(periods, start.hour * 60 + start.minute)[0]
        return tr.energy_charge_fen(e_wh, rate)
    # boundaries: every period edge (minute of day) on every calendar day touched
    edges = sorted({p[0] for p in periods} | {1440})
    cuts = [start]
    day = start.normalize()
    while day <= end:
        for m in edges:
            t = day + pd.Timedelta(minutes=m)
            if start < t < end:
                cuts.append(t)
        day += pd.Timedelta(days=1)
    cuts = sorted(set(cuts)) + [end]
    cost_1e4 = Decimal(0)  # in 1e-4 CNY * Wh*... keep exact with Decimal
    for a, b in zip(cuts[:-1], cuts[1:]):
        if b <= a:
            continue
        mid = a + (b - a) / 2
        rate = tr.rate_at(periods, mid.hour * 60 + mid.minute)[0]
        seg_wh = Decimal(e_wh) * Decimal((b - a).total_seconds()) / Decimal(total)
        cost_1e4 += seg_wh * rate
    # same round-half-up policy as the main rule: floor((x + 50,000) / 100,000)
    return int((cost_1e4 + Decimal(50_000)) // Decimal(100_000))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--tou", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    periods = tr.load_tou(a.tou)
    man = pd.read_csv(a.manifest, dtype={"charging_post_id": str})
    raw = pd.read_csv(a.source, encoding="gb18030", dtype=str, keep_default_na=False)
    src = raw.apply(lambda s: s.str.strip(" \t\r\n"))

    rows = []
    for _, m in man.iterrows():
        s = src.iloc[int(m.source_row) - 1]
        st, en = pd.Timestamp(s["Start Time"]), pd.Timestamp(s["End Time"])
        e = int(m.energy_wh)
        rate = tr.rate_at(periods, st.hour * 60 + st.minute)[0]
        a_start = tr.energy_charge_fen(e, rate)
        a_pro = prorata_energy_charge_fen(periods, e, st, en)
        rows.append({"sample_id": m.sample_id, "set": m.set, "source_row": int(m.source_row),
                     "duration_min": round((en - st).total_seconds() / 60, 1), "energy_wh": e,
                     "crosses_rate_change": int(tr.crosses_rate_change(periods, st, en)),
                     "energy_charge_start_fen": a_start, "energy_charge_prorata_fen": a_pro,
                     "diff_fen": a_start - a_pro})
    d = pd.DataFrame(rows)
    d["gross_start_fen"] = d.energy_charge_start_fen + tr.SERVICE_FEE_FEN
    d["gross_prorata_fen"] = d.energy_charge_prorata_fen + tr.SERVICE_FEE_FEN
    d["rel_diff_gross_pct"] = (d.gross_start_fen - d.gross_prorata_fen) / d.gross_prorata_fen * 100
    d.to_csv(a.out, index=False, lineterminator="\n")

    def summ(x, label):
        r = x.rel_diff_gross_pct
        print(f"{label}: n={len(x)} | mean {r.mean():+.2f}% | median {r.median():+.2f}% | "
              f"p10 {r.quantile(.1):+.2f}% p90 {r.quantile(.9):+.2f}% | min {r.min():+.1f}% max {r.max():+.1f}% | "
              f"|diff|<=1 fen: {(x.diff_fen.abs() <= 1).mean() * 100:.1f}% | "
              f"total gross start {x.gross_start_fen.sum() / 100:.2f} vs prorata {x.gross_prorata_fen.sum() / 100:.2f} CLT "
              f"({(x.gross_start_fen.sum() / x.gross_prorata_fen.sum() - 1) * 100:+.2f}%)")

    st_ = d[d.set == "strat"]
    summ(st_, "strat1000 all")
    summ(st_[st_.crosses_rate_change == 0], "strat1000 non-crossing")
    summ(st_[st_.crosses_rate_change == 1], "strat1000 crossing")
    print("crossing share:", round(st_.crosses_rate_change.mean(), 4))
    print("sanity: non-crossing sessions must match exactly ->",
          int((st_[st_.crosses_rate_change == 0].diff_fen.abs() > 1).sum()), "with |diff| > 1 fen")
    over = st_[st_.crosses_rate_change == 1]
    print("crossing: start-rule higher than prorata in", round((over.diff_fen > 0).mean() * 100, 1),
          "% | lower in", round((over.diff_fen < 0).mean() * 100, 1), "%")
    print("duration (min) median crossing vs non-crossing:",
          over.duration_min.median(), st_[st_.crosses_rate_change == 0].duration_min.median())


if __name__ == "__main__":
    main()
