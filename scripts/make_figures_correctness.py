"""Raw results -> figures for C1 (T1-02) and H6 (T2-02). Never edit figures by hand.

    python3 -I scripts/make_figures_correctness.py   # -> results/figures/Fig_*.pdf + .png (300 dpi)
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paper_style import COLORS, GREY, MARKERS, save, setup  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / "results"
RAW, FIG = ROOT / "raw", ROOT / "figures"


def fig_t1_02():
    """KS distance of energy to the eligible population for 31 seeds, with seed 355 and replay100 marked."""
    d = pd.read_csv(RAW / "T1-02_draws.csv")
    s = d[(d.method == "stratified") & (d.metric == "ks_d_energy")]
    rep = float(d[(d.method == "replay100") & (d.metric == "ks_d_energy")].value.iloc[0])
    fig, ax = setup("single", height_ratio=0.45)
    rng = np.random.default_rng(0)                    # jitter only, for display
    other = s[s.seed != 355]
    ax.scatter(other.value, rng.uniform(-0.15, 0.15, len(other)), s=12, color=COLORS[0], marker=MARKERS[0],
               label=f"stratified, other seeds (n = {len(other)})")
    main = float(s[s.seed == 355].value.iloc[0])
    ax.scatter([main], [0], s=40, color=COLORS[1], marker=MARKERS[1], zorder=3, label="stratified, seed 355 (used)")
    ax.axvline(0.043, color=GREY, ls="--", lw=0.8)
    ax.text(0.0435, 0.33, "bound 0.043", fontsize=6.5, color=GREY)
    ax.scatter([rep], [-0.5], s=30, color=COLORS[3], marker=MARKERS[3], label="replay100 (context)")
    ax.set_yticks([0, -0.5], ["n = 1,000", "n = 100"])
    ax.set_ylim(-0.8, 0.45)
    ax.set_xlim(0, 0.12)
    ax.set_xlabel("KS distance of energy to the 350,085 eligible sessions")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.32), ncol=2, fontsize=6)
    save(fig, "Fig_T1-02_ks_by_seed", FIG)


def fig_t2_02():
    """(a) per-session difference of crossing sessions; (b) bootstrap distribution of the total difference."""
    d = pd.read_csv(RAW / "T2-02_sessions.csv")
    b = pd.read_csv(RAW / "T2-02_bootstrap.csv")
    fig, (a1, a2) = setup("double", height_ratio=0.28, ncols=2)
    cr = d[d.crosses_rate_change == 1].rel_diff_gross_pct
    a1.hist(cr, bins=40, color=COLORS[0], edgecolor="white", linewidth=0.3)
    a1.axvline(0, color="black", lw=0.6)
    a1.set_xlabel("Per-session gross difference, start rule vs pro-rata (%)")
    a1.set_ylabel("Sessions")
    a1.text(0.98, 0.95, f"crossing sessions, n = {len(cr)}\n(non-crossing: {len(d) - len(cr)}, all 0)",
            transform=a1.transAxes, ha="right", va="top", fontsize=6.5)
    tot = 100 * (d.gross_start_fen.sum() / d.gross_prorata_fen.sum() - 1)
    lo, hi = np.percentile(b.total_gross_diff_pct, [2.5, 97.5])
    a2.hist(b.total_gross_diff_pct, bins=40, color=COLORS[2], edgecolor="white", linewidth=0.3)
    a2.axvspan(-3, 3, color="#E5E7EB", alpha=0.5, lw=0, zorder=0)
    for x, ls in ((tot, "-"), (lo, ":"), (hi, ":")):
        a2.axvline(x, color="black", lw=0.8, ls=ls)
    a2.set_xlim(min(-3.5, b.total_gross_diff_pct.min() - 0.2), max(3.5, b.total_gross_diff_pct.max() + 0.2))
    a2.set_xlabel("Total gross difference, 1,000 sessions (%)")
    a2.set_ylabel("Bootstrap resamples")
    a2.text(0.02, 0.95, f"observed {tot:+.2f}%\n95% CI [{lo:+.2f}; {hi:+.2f}]\nshaded: registered ±3%\n"
            f"n = {len(b)} resamples", transform=a2.transAxes, ha="left", va="top", fontsize=6.5,
            bbox=dict(facecolor="white", edgecolor="none", pad=1.5))
    a1.text(-0.12, 1.02, "(a)", transform=a1.transAxes, fontsize=8)
    a2.text(-0.12, 1.02, "(b)", transform=a2.transAxes, fontsize=8)
    save(fig, "Fig_T2-02_start_vs_prorata", FIG)


if __name__ == "__main__":
    fig_t1_02()
    fig_t2_02()
