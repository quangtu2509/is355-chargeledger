import datetime as dt
import platform
import sys
from decimal import Decimal, ROUND_HALF_UP

import pandas as pd

BASE = "https://raw.githubusercontent.com/quangtu2509/is355-chargeledger/main/data_prep/"
OUT_CSV = "T1-01X_independent_bills.csv"
SERVICE_FEE_FEN = 20
RATES = (3784, 9014, 12064)


def rate_for_minute(m: int) -> int:
    if 0 <= m < 480:
        return 3784
    elif 480 <= m < 660:
        return 9014
    elif 660 <= m < 780:
        return 3784
    elif 780 <= m < 1140:
        return 9014
    elif 1140 <= m < 1260:
        return 12064
    elif 1260 <= m < 1320:
        return 9014
    elif 1320 <= m < 1440:
        return 3784
    else:
        raise ValueError("minute must be from 0 to 1439")


def amount_fen(energy_wh: int, rate: int) -> int:
    energy_charge_fen = (energy_wh * rate + 50_000) // 100_000
    return max(0, energy_charge_fen + SERVICE_FEE_FEN)


def amount_fen_decimal(energy_wh: int, rate: int) -> int:
    kwh = Decimal(energy_wh) / Decimal(1000)
    cny_per_kwh = Decimal(rate) / Decimal(10000)
    fen = (kwh * cny_per_kwh * 100).quantize(
        Decimal(1),
        rounding=ROUND_HALF_UP
    )
    return max(0, int(fen) + SERVICE_FEE_FEN)


def self_check():
    seen = {rate_for_minute(m) for m in range(1440)}
    assert seen == set(RATES), f"rates seen: {seen}"

    assert rate_for_minute(21 * 60 + 27) == 9014
    assert amount_fen(37650, 9014) == 3414

    for r in RATES:
        for e in range(0, 300_001):
            a = amount_fen(e, r)
            b = amount_fen_decimal(e, r)
            assert a == b, (
                f"E={e} r={r}: integer {a} != decimal {b}"
            )

    print(
        "self-check passed: 1440 minutes, "
        "worked example, 3 x 300,001 energies"
    )


def main():
    print("T1-01X independent reference bill")

    print(
        "run_utc:",
        dt.datetime.now(dt.timezone.utc).isoformat(
            timespec="seconds"
        )
    )

    print(
        "python:",
        sys.version.split()[0],
        "| pandas:",
        pd.__version__,
        "| platform:",
        platform.platform()
    )

    self_check()

    m = pd.read_csv(
        BASE + "sample_manifest.csv",
        usecols=["sample_id", "start_time", "energy_wh"]
    )

    assert len(m) == 1100 and m.sample_id.is_unique, len(m)

    t = pd.to_datetime(m.start_time.str.strip())

    m["minute"] = t.dt.hour * 60 + t.dt.minute

    m["rate"] = [
        rate_for_minute(int(x))
        for x in m.minute
    ]

    m["amount_fen"] = [
        amount_fen(int(e), int(r))
        for e, r in zip(m.energy_wh, m.rate)
    ]

    m["energy_charge_fen"] = (
        m.amount_fen - SERVICE_FEE_FEN
    )

    m[
        [
            "sample_id",
            "minute",
            "rate",
            "energy_charge_fen",
            "amount_fen"
        ]
    ].to_csv(OUT_CSV, index=False)

    print(
        f"wrote {OUT_CSV}: {len(m)} sessions, "
        f"total {m.amount_fen.sum() / 100:,.2f} CLT"
    )

    ref = pd.read_csv(
        BASE + "expected_bills.csv",
        usecols=["sample_id", "amount_fen"]
    )

    j = m.merge(
        ref,
        on="sample_id",
        suffixes=("_independent", "_reference"),
        validate="one_to_one"
    )

    diff = j[
        j.amount_fen_independent != j.amount_fen_reference
    ]

    print(
        f"sessions compared: {len(j)}; "
        f"matching: {len(j) - len(diff)}; "
        f"differing: {len(diff)}"
    )

    print(
        f"total independent: "
        f"{j.amount_fen_independent.sum() / 100:,.2f} CLT; "
        f"total reference: "
        f"{j.amount_fen_reference.sum() / 100:,.2f} CLT"
    )

    if len(diff):
        print(
            "differing sessions "
            "(do not change the code to make them match; report them):"
        )

        print(
            diff[
                [
                    "sample_id",
                    "minute",
                    "rate",
                    "amount_fen_independent",
                    "amount_fen_reference"
                ]
            ].to_string(index=False)
        )


if __name__ == "__main__":
    main()
