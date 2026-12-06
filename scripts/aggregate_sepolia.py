"""Raw Sepolia results -> tables and figures for T5-02 (H5) and T6-02. Skips quietly when the raw files are absent.

    python3 -I scripts/aggregate_sepolia.py [results_dir]

  Tab_T5-02_latency   per function x window: n sent, success, failed, timeout, re-sent; latency median with an
                      order-statistic 95% CI (ranks n/2 +- 0.98 sqrt(n), Week 4 Table 4), p95 (indicative), max
  Tab_T5-02_gas_cost  gas on Sepolia vs the same calls on Anvil (per call, paired by session), effective gas price,
                      ETH per session
  Tab_T6-02_readback  settled events read back through the RPC vs the reference bills
  Fig_T5-02_latency_ecdf  ECDF of latency per function and window (1 confirmation)
Latency = monotonic-clock seconds from the first send to the first receipt seen by polling (1 s), so it includes up
to about 1 s of polling delay; registered H5 bounds: median 12-24 s, p95 <= 48 s, failures <= 2%,
gas within +-1% of Anvil; rejected if median > 36 s, p95 > 72 s or failures > 2%.
Rows with valid = 0 (refused by the RPC before broadcast, not mined after a re-send refused for lack of funds,
interrupted runs, pays not attempted) are not network outcomes: they are counted in their own column and left out
of the latency and failure statistics (results/DEVIATIONS.md row 17). Rows without the column count as valid.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paper_style import COLORS, LINES, MARKERS, save, setup  # noqa: E402

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "results"
RAW, TAB, FIG = ROOT / "raw", ROOT / "tables", ROOT / "figures"


def write(df, stem, caption):
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / f"{stem}.csv", index=False)
    with open(TAB / f"{stem}.tex", "w", encoding="utf-8") as f:
        f.write(df.to_latex(index=False, float_format="%.4g", caption=caption, label=f"tab:{stem}", na_rep="--",
                            escape=True))
    print(f"wrote {stem}.csv/.tex ({len(df)} rows)")


def median_ci(x):
    x = np.sort(np.asarray(x, dtype=float)); n = len(x)
    if n < 6:
        return np.nan, np.nan
    lo = int(np.floor(n / 2 - 0.98 * np.sqrt(n))); hi = int(np.ceil(n / 2 + 0.98 * np.sqrt(n)))
    return x[max(lo, 1) - 1], x[min(hi, n) - 1]


def latency(d_all):
    rows = []
    groups = [(f, "window", w) for w in sorted(d_all.window.unique()) for f in ("register_session", "pay_session")]
    groups += [(f, "segment", g) for g in sorted(d_all.segment.unique()) if d_all.segment.nunique() > d_all.window.nunique()
               for f in ("register_session", "pay_session")]
    groups += [(f, "window", "A+B") for f in ("register_session", "pay_session")]
    for f, col, w in groups:
        sel = (d_all.function == f) & ((d_all[col] == w) if w != "A+B" else True)
        bad = d_all[sel & (d_all.valid == 0)]
        g = d_all[sel & (d_all.valid == 1)]
        ok = g[g.status == "success"].latency_s.dropna()
        lo, hi = median_ci(ok)
        rows.append(dict(function=f, window=w, sent=len(g), success=int((g.status == "success").sum()),
                         invalid_not_network=len(bad),
                         reverted_or_failed=int(g.status.isin(["reverted", "failed"]).sum()),
                         timeout=int((g.status == "timeout").sum()), resent=int((g.attempts > 1).sum()),
                         failure_rate_pct=100 * (1 - (g.status == "success").mean()) if len(g) else np.nan,
                         median_s=ok.median(), median_ci95_low=lo, median_ci95_high=hi,
                         p95_s=ok.quantile(0.95), max_s=ok.max()))
    write(pd.DataFrame(rows), "Tab_T5-02_latency",
          "T5-02 (H5): confirmation latency on Sepolia (1 confirmation; seconds from first send to first receipt, "
          "polled every 1 s); median with order-statistic 95\\% CI; p95 indicative for n < 100; variant F; "
          "50 sessions per window")
    return rows


def gas_cost(d, anv):
    d = d[(d.status == "success") & (d.valid == 1)]
    rows = []
    for f in ("register_session", "pay_session"):
        s = d[d.function == f].set_index("sample_id").gas_used
        a = anv[(anv.function == f) & (anv.status == "success")].set_index("sample_id").gas_used
        j = pd.concat([s.rename("sepolia"), a.rename("anvil")], axis=1, join="inner")
        diff = 100 * (j.sepolia / j.anvil - 1)
        price = d[d.function == f].effective_gas_price_gwei
        rows.append(dict(function=f, pairs=len(j), sepolia_gas_mean=j.sepolia.mean(), anvil_gas_mean=j.anvil.mean(),
                         diff_pct_mean=diff.mean(), diff_pct_max_abs=diff.abs().max(),
                         gas_price_gwei_median=price.median(), gas_price_gwei_min=price.min(),
                         gas_price_gwei_max=price.max(), cost_eth_mean=d[d.function == f].cost_eth.mean()))
    sess = d.groupby("sample_id").cost_eth.sum()
    sess = sess[d.groupby("sample_id").function.nunique() == 2]
    rows.append(dict(function="session (register + pay)", pairs=len(sess), cost_eth_mean=sess.mean(),
                     gas_price_gwei_median=d.effective_gas_price_gwei.median()))
    write(pd.DataFrame(rows), "Tab_T5-02_gas_cost",
          "T5-02 (H5): gas used on Sepolia vs the same calls in the same order on Anvil (paired by session) and the "
          "cost in SepoliaETH at the effective gas price paid")


def fig(d):
    fig, ax = setup(2.2, height_ratio=0.82)
    k = 0
    for w in sorted(d.window.unique()):
        for f, lab in (("register_session", "register"), ("pay_session", "pay")):
            x = np.sort(d[(d.window == w) & (d.function == f) & (d.status == "success") & (d.valid == 1)]
                        .latency_s.dropna())
            if len(x) == 0:
                continue
            ax.step(x, np.arange(1, len(x) + 1) / len(x), where="post", color=COLORS[k], linestyle=LINES[k],
                    label=f"{lab}, {w} (n = {len(x)})")
            k += 1
    ax.axvline(12, color="#9CA3AF", lw=0.6, ls=":")
    ax.text(12.5, 0.03, "1 block (12 s)", fontsize=7, color="#6B7280")
    ax.set_xlabel("Latency to 1 confirmation on Sepolia (s)")
    ax.set_ylabel("Share of transactions")
    ax.set_ylim(0, 1.02)
    ax.legend(loc="center right", fontsize=7, title="function, window", title_fontsize=7)
    save(fig, "Fig_T5-02_latency_ecdf", FIG)


def readback():
    r = pd.read_csv(RAW / "T6-02_readback.csv")
    rows = [dict(window=w, sessions=len(g), events=int(g.events.sum()), rows_match=int(g.match.sum()),
                 total_reference_clt=g.reference_fen.sum() / 100, total_events_clt=g.event_amount_fen.sum() / 100)
            for w, g in list(r.groupby("window")) + [("A+B", r)]]
    write(pd.DataFrame(rows), "Tab_T6-02_readback",
          "T6-02 (H1, H5): SessionSettled events read back through the RPC after 2 confirmations vs the reference bills")


if __name__ == "__main__":
    lat = RAW / "T5-02_latency.csv"
    if not lat.exists():
        print("aggregate_sepolia: results/raw/T5-02_latency.csv not found; T5-02/T6-02 not run yet, skipped")
        sys.exit(0)
    d = pd.read_csv(lat)
    if "valid" not in d.columns:
        d["valid"] = 1
    d["valid"] = d["valid"].fillna(1).astype(int)
    if "segment" not in d.columns:
        d["segment"] = d.window + "1"
    d["segment"] = d["segment"].fillna(d.window + "1")
    d = d[d.window.isin(["A", "B"])]
    latency(d)
    if (RAW / "T5-02_anvil_gas.csv").exists():
        gas_cost(d, pd.read_csv(RAW / "T5-02_anvil_gas.csv"))
    fig(d)
    if (RAW / "T6-02_readback.csv").exists():
        readback()
