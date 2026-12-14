"""Raw results -> two small tables used by the revised report (added 14/12/2026, DEVIATIONS row 26).

    python3 -I scripts/aggregate_fees.py [results_dir]

  Tab_T5-02_pay_split   Anvil pay_session gas of the 100-session Sepolia subset (results/raw/T5-02_anvil_gas.csv),
                        split by whether the payment is the first one to its station. The station is chosen as in
                        experiments/run_sepolia.py: STATIONS[charging_post_id % 10]; the first payment to a station
                        creates its token balance slot. Explains why this mean (89,310) is above the 87,599 of
                        Tab_T2-01_gas, which pays stations that already hold tokens.
  Tab_fee_vs_bill       gas per session of variant F (Sepolia measured; Anvil --hardfork amsterdam) against the mean
                        reference bill of the 1,100 replayed sessions: fee in ETH at 1 gwei and the ETH price (CNY) at
                        which the fee equals the mean bill and 1% of it. A derived calculation, no price data used.
Inputs are raw files only, except Tab_T2-01_gas_amsterdam.csv, which aggregate_amsterdam.py writes earlier in
`make results`.
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results"
RAW, TAB = ROOT / "raw", ROOT / "tables"
DATA = ROOT.parent / "data_prep"
GWEI = 1.0


def write(df, stem, caption):
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / f"{stem}.csv", index=False)
    with open(TAB / f"{stem}.tex", "w", encoding="utf-8") as f:
        f.write(df.to_latex(index=False, float_format="%.6g", caption=caption, label=f"tab:{stem}", na_rep="--",
                            escape=True))
    print(f"wrote {stem}.csv/.tex ({len(df)} rows)")


def pay_split():
    anv = pd.read_csv(RAW / "T5-02_anvil_gas.csv")
    man = pd.read_csv(DATA / "sample_manifest.csv", dtype={"sample_id": str})
    post = man.set_index("sample_id").charging_post_id
    pay = anv[(anv.function == "pay_session") & (anv.status == "success")].copy()
    pay["nonce"] = pay.nonce.astype(int)
    pay = pay.sort_values("nonce")
    pay["station"] = pay.sample_id.map(post).astype(int) % 10
    pay["first_to_station"] = ~pay.duplicated("station")
    rows = []
    for label, sel in [("first payment to the station", pay.first_to_station),
                       ("station already holds tokens", ~pay.first_to_station),
                       ("all", pay.first_to_station | ~pay.first_to_station)]:
        g = pay[sel].gas_used
        rows.append(dict(payments=label, n=len(g), gas_mean=g.mean(), gas_min=g.min(), gas_max=g.max()))
    write(pd.DataFrame(rows), "Tab_T5-02_pay_split",
          "Anvil pay\\_session gas of variant F on the 100-session Sepolia subset, by first payment to each of "
          "the 10 stations (station = post id mod 10, as in run\\_sepolia.py)")


def fee_vs_bill():
    bills = pd.read_csv(RAW / "T1-01_bills.csv")
    b = bills[bills.variant == "F"].reference_amount_fen
    mean_bill_cny = b.mean() / 100
    lat = pd.read_csv(RAW / "T5-02_latency.csv")
    if "valid" not in lat.columns:
        lat["valid"] = 1
    lat = lat[(lat.status == "success") & (lat.valid.fillna(1).astype(int) == 1)]
    sep = sum(lat[lat.function == f].gas_used.mean() for f in ("register_session", "pay_session"))
    ams = pd.read_csv(TAB / "Tab_T2-01_gas_amsterdam.csv").set_index("variant").loc["F", "session_amsterdam"]
    rows = []
    for label, gas in [("F on Sepolia (measured, 100 sessions, mean register + mean pay)", sep),
                       ("F under Amsterdam on Anvil (1,000 sessions, pay to a known station)", ams)]:
        fee_eth = gas * GWEI * 1e-9
        rows.append(dict(case=label, gas_per_session=gas, gas_price_gwei=GWEI, fee_eth=fee_eth,
                         mean_bill_cny=mean_bill_cny, sessions_for_bill=len(b),
                         eth_cny_fee_equals_bill=mean_bill_cny / fee_eth,
                         eth_cny_fee_equals_1pct_bill=0.01 * mean_bill_cny / fee_eth))
    write(pd.DataFrame(rows), "Tab_fee_vs_bill",
          "Fee of one session of variant F at 1 gwei against the mean reference bill of the 1,100 replayed "
          "sessions: ETH price (CNY) at which the fee equals the bill and 1\\% of the bill (derived; no price data)")


def fee_vs_operator_bill():
    """Added 14/12/2026 (DEVIATIONS row 30): the same thresholds against the operator's recorded amounts of all
    350,085 eligible sessions (T1-05 aggregates, results/raw/T1-05_groups.csv), gross and paid."""
    p = RAW / "T1-05_groups.csv"
    if not p.exists():
        print("aggregate_fees: no T1-05_groups.csv; Tab_fee_vs_operator_bill skipped")
        return
    g = pd.read_csv(p)
    n = int(g.n.sum())
    fee = pd.read_csv(TAB / "Tab_fee_vs_bill.csv")
    rows = []
    for _, r in fee.iterrows():
        for amount, col in [("operator gross amount", "op_gross"), ("operator paid amount", "op_paid")]:
            mean_cny = g[col].sum() / n / 100
            rows.append(dict(case=r.case, gas_per_session=r.gas_per_session, gas_price_gwei=r.gas_price_gwei,
                             fee_eth=r.fee_eth, bill=amount, mean_bill_cny=mean_cny, sessions_for_bill=n,
                             eth_cny_fee_equals_bill=mean_cny / r.fee_eth,
                             eth_cny_fee_equals_1pct_bill=0.01 * mean_cny / r.fee_eth))
    write(pd.DataFrame(rows), "Tab_fee_vs_operator_bill",
          "Fee of one session of variant F at 1 gwei against the operator's mean recorded amount (gross and paid) "
          "of the 350,085 eligible sessions: ETH price (CNY) at which the fee equals the amount and 1\\% of it")


if __name__ == "__main__":
    pay_split()
    fee_vs_bill()
    fee_vs_operator_bill()
