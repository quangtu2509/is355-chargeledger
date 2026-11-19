#!/usr/bin/env python3
"""ChargeLedger - independent integer reference for the experimental TOU bill.

Rule (one place, so the contract and the tests agree):
  * Tariff tier is chosen from the session START time (minute of day), using
    Time-of-use_Price.csv. Sessions that cross a tariff change are billed entirely at
    the start-time rate (flag crosses_rate_change marks them).
  * Rates are kept as integers in units of 1e-4 CNY per kWh (3784, 9014, 12064).
  * energy_charge_fen = (energy_wh * rate + 50_000) // 100_000      (round half up)
  * gross_fen         = energy_charge_fen + SERVICE_FEE_FEN          (experimental, 20 fen)
  * amount_fen        = max(0, gross_fen - discount_fen)             (discount default 0)
  1 CLT smallest unit = 1 experimental fen (CLT has 2 decimals).

Usage:
  python3 -I tou_reference.py --selftest
  python3 -I tou_reference.py --source Charging_Data.csv --tou Time-of-use_Price.csv \
      --manifest sample_manifest.csv --out expected_bills.csv
"""
import argparse
import sys
from decimal import Decimal, ROUND_HALF_UP

import pandas as pd

SERVICE_FEE_FEN = 20
EXPECTED_RATES = {3784, 9014, 12064}


def load_tou(path):
    t = pd.read_csv(path, dtype=str)
    periods = []
    for _, r in t.iterrows():
        a, b = r["Time Period"].strip().split("-")
        sm = int(a[:2]) * 60 + int(a[3:])
        em = int(b[:2]) * 60 + int(b[3:])
        if b == "23:59":  # file writes the last period as 22:00-23:59; treat as 24:00
            em = 1440
        rate = Decimal(r["Electricity Price(Yuan/kWh)"].strip()) * 10000
        assert rate == rate.to_integral_value()
        periods.append((sm, em, int(rate), r["Time Period"].strip()))
    return periods


def rate_at(periods, minute_of_day):
    hits = [p for p in periods if p[0] <= minute_of_day < p[1]]
    assert len(hits) == 1, (minute_of_day, hits)
    return hits[0][2], hits[0][3]


def energy_charge_fen(energy_wh, rate_1e4):
    return (energy_wh * rate_1e4 + 50_000) // 100_000


def amount_fen(energy_wh, rate_1e4, service_fen=SERVICE_FEE_FEN, discount_fen=0):
    return max(0, energy_charge_fen(energy_wh, rate_1e4) + service_fen - discount_fen)


def energy_charge_decimal(energy_wh, rate_1e4):
    """Independent check with Decimal arithmetic and explicit ROUND_HALF_UP."""
    fen = Decimal(energy_wh) / 1000 * Decimal(rate_1e4) / 10000 * 100
    return int(fen.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def crosses_rate_change(periods, start, end):
    """True if the rate differs at any whole-hour boundary inside (start, end]."""
    if end <= start:
        return False
    for h in pd.date_range(start.ceil("h"), end, freq="h"):
        prev = rate_at(periods, ((h - pd.Timedelta(minutes=1)).hour * 60 + 59))[0]
        cur = rate_at(periods, h.hour * 60 + h.minute)[0]
        if prev != cur:
            return True
    return False


def selftest(periods):
    # 1) the 7 periods tile the whole day exactly once and map to the 3 published rates
    seen = {rate_at(periods, m)[0] for m in range(1440)}
    assert seen == EXPECTED_RATES, seen
    # 2) worked examples
    assert energy_charge_fen(3780, 3784) == 143          # 14,303,520 -> 143 fen
    assert energy_charge_fen(3780, 12064) == 456         # 45,601,920 -> 456 fen
    assert amount_fen(3780, 3784) == 163
    assert amount_fen(3780, 3784, discount_fen=10_000) == 0
    # 3) integer formula == Decimal ROUND_HALF_UP for every energy value up to 300 kWh
    for r in sorted(EXPECTED_RATES):
        for e in range(0, 300_001):
            assert energy_charge_fen(e, r) == energy_charge_decimal(e, r), (e, r)
    # 4) exact half-fen boundary rounds up
    hits = [(e, r) for r in sorted(EXPECTED_RATES) for e in range(1, 100_001)
            if (e * r) % 100_000 == 50_000]
    assert hits, "no exact half-fen case found"
    e, r = hits[0]
    assert energy_charge_fen(e, r) == (e * r) // 100_000 + 1
    return len(hits), hits[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tou", default=None)
    ap.add_argument("--source")
    ap.add_argument("--manifest")
    ap.add_argument("--out")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if not a.tou:
        sys.exit("--tou is required")
    periods = load_tou(a.tou)
    n_half, ex = selftest(periods)
    print(f"selftest OK ({n_half} exact half-fen cases up to 100 kWh; first = {ex})")
    if a.selftest and not a.manifest:
        return

    man = pd.read_csv(a.manifest, dtype={"charging_post_id": str})
    raw = pd.read_csv(a.source, encoding="gb18030", dtype=str, keep_default_na=False)
    src = raw.apply(lambda s: s.str.strip(" \t\r\n"))

    rows = []
    for _, m in man.iterrows():
        s = src.iloc[int(m.source_row) - 1]  # 1-based data row
        # re-derive the inputs from the source file, independently of the manifest
        e_wh = int(Decimal(s["Transaction power/kwh"]) * 1000)
        assert e_wh == int(m.energy_wh), (m.sample_id, e_wh, m.energy_wh)
        assert s["Start Time"] == m.start_time, (m.sample_id, s["Start Time"], m.start_time)
        assert int(Decimal(s["Actual Payment/Yuan"]) * 100) == int(m.historical_paid_fen)
        st = pd.Timestamp(s["Start Time"]); en = pd.Timestamp(s["End Time"])
        rate, label = rate_at(periods, st.hour * 60 + st.minute)
        ec = energy_charge_fen(e_wh, rate)
        amt = amount_fen(e_wh, rate)
        assert ec == energy_charge_decimal(e_wh, rate)
        rows.append({
            "sample_id": m.sample_id, "set": m.set, "source_row": int(m.source_row),
            "start_time": m.start_time, "energy_wh": e_wh,
            "tou_period": label, "rate_1e4_cny_per_kwh": rate,
            "energy_charge_fen": ec, "service_fee_fen": SERVICE_FEE_FEN,
            "discount_fen": 0, "amount_fen": amt, "amount_clt": f"{amt // 100}.{amt % 100:02d}",
            "crosses_rate_change": int(crosses_rate_change(periods, st, en)),
        })
    out = pd.DataFrame(rows)
    out.to_csv(a.out, index=False, lineterminator="\n")
    print("rows:", len(out), "| all source re-derivations match the manifest")
    print("by tier:", out.groupby("rate_1e4_cny_per_kwh").size().to_dict())
    print("crosses_rate_change share:", round(out.crosses_rate_change.mean(), 4))
    print("amount_fen min/median/max:", int(out.amount_fen.min()), int(out.amount_fen.median()), int(out.amount_fen.max()))


if __name__ == "__main__":
    main()
