"""Raw results / tables -> figures for H3 and H4 (T1-03, T2-01, T5-01). Never edit figures by hand.

    python3 -I scripts/aggregate_h3_h4.py      # tables first
    python3 -I scripts/make_figures_h3_h4.py   # -> results/figures/Fig_*.pdf + .png (300 dpi)

Style from the Week 5 Results Kit (scripts/paper_style.py): Okabe-Ito colours paired with hatches or
markers so every figure reads in greyscale; no title inside the figure.
"""
import sys
from pathlib import Path

import matplotlib.patches as mpatches
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paper_style import COLORS, GREY, LINES, MARKERS, save, setup  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / "results"
RAW, TAB, FIG = ROOT / "raw", ROOT / "tables", ROOT / "figures"

# One fixed colour / marker / hatch per variant, the same in every figure.
VAR = ["B", "G", "H", "B2", "F2", "F"]
STYLE = {v: dict(color=COLORS[i], marker=MARKERS[i], ls=LINES[i]) for i, v in enumerate(VAR)}
HATCH = {"B": "", "G": "....", "H": "xxx", "B2": "///", "F2": "", "F": "\\\\\\"}
CLASS_LABEL = {"duplicate": "duplicate", "energy": "energy", "start": "start minute", "post_id": "post id",
               "hist_gross": "hist. gross", "hist_paid": "hist. paid", "schema_tag": "schema tag"}


def fig_t1_03():
    """Accepted attempts per attack class and variant, with exact 95% intervals."""
    df = pd.read_csv(TAB / "Tab_T1-03_acceptance.csv")
    classes = list(CLASS_LABEL)
    variants = ["B", "B2", "F2", "F"]
    fig, ax = setup("double", height_ratio=0.32)
    w = 0.2
    for j, v in enumerate(variants):
        d = df[df.variant == v].set_index("attack_class").loc[classes]
        x = np.arange(len(classes)) + (j - 1.5) * w
        y = 100 * d["rate"].to_numpy()
        lo, hi = 100 * d["cp95_low"].to_numpy(), 100 * d["cp95_high"].to_numpy()
        ax.bar(x, y, w, color=STYLE[v]["color"], hatch=HATCH[v], edgecolor="white", linewidth=0.3, label=v)
        ax.errorbar(x, y, yerr=[y - lo, hi - y], fmt="none", ecolor="black", elinewidth=0.6, capsize=1.5)
        for xi, yi, k in zip(x, y, d["accepted"]):
            if k == 0:
                ax.text(xi, 2.5, "0", ha="center", va="bottom", fontsize=6)
    ax.axvline(2.5, color=GREY, linewidth=0.6, linestyle=":")
    ax.text(1.0, 108, "fields that change the bill or its tier", ha="center", fontsize=7, color=GREY)
    ax.text(4.5, 108, "fields outside the bill", ha="center", fontsize=7, color=GREY)
    ax.set_xticks(range(len(classes)), [CLASS_LABEL[c] for c in classes])
    ax.set_ylim(0, 118)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel("Accepted payments (%)")
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.16))
    ax.text(0.995, -0.30, "n = 200 attempts per bar; whiskers: exact 95% interval", transform=ax.transAxes,
            ha="right", fontsize=6, color=GREY)
    save(fig, "Fig_T1-03_acceptance_by_class", FIG)


def fig_t2_01_matrix():
    """16 abuse cases x 6 variants: blocked or accepted, all as predicted."""
    raw = pd.read_csv(RAW / "T2-01_matrix.csv")
    cases = list(dict.fromkeys(raw["case"]))
    m = raw.pivot(index="case", columns="variant", values="observed_blocked").loc[cases, VAR]
    pred = raw.pivot(index="case", columns="variant", values="predicted_blocked").loc[cases, VAR]
    fig, ax = setup(5.0, height_ratio=0.85)
    ax.grid(False)
    ax.imshow(m.to_numpy(), cmap=__import__("matplotlib.colors").colors.ListedColormap(["#F3D2C1", "#CFE3F1"]),
              aspect="auto", vmin=0, vmax=1)
    for i in range(len(cases)):
        for j in range(len(VAR)):
            b = m.iat[i, j]
            ax.text(j, i, "blocked" if b else "accepted", ha="center", va="center", fontsize=6,
                    color="#374151" if b else "black", fontweight="normal" if b else "bold")
            if b != pred.iat[i, j]:
                ax.add_patch(mpatches.Rectangle((j - .5, i - .5), 1, 1, fill=False, ec="red", lw=1.2))
    tot = m.sum().astype(int)
    ax.set_xticks(range(len(VAR)), [f"{v}\n{tot[v]}/16" for v in VAR])
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(cases)), [c.replace("_", " ", 1).replace("_", " ") for c in cases], fontsize=6)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ok = int((m.to_numpy() == pred.to_numpy()).sum())
    ax.set_xlabel(f"observed = predicted in {ok}/{m.size} cells (a mismatch would be outlined in red)",
                  fontsize=6, color=GREY)
    save(fig, "Fig_T2-01_abuse_matrix", FIG)


def fig_t2_01_gas():
    """Gas per session = register + pay to a known recipient, stacked, with ratio to B and to B2."""
    g = pd.read_csv(TAB / "Tab_T2-01_gas.csv").set_index("variant").loc[VAR]
    r = pd.read_csv(TAB / "Tab_T2-01_paired_ratio.csv")
    ratio = {(a, b): x for a, b, x in zip(r.variant, r.baseline, r.ratio_mean)}
    fig, ax = setup("double", height_ratio=0.30)
    y = np.arange(len(VAR))[::-1]
    reg, pay = g["register_mean"] / 1000, g["pay_known_mean"] / 1000
    for yi, v in zip(y, VAR):
        c = STYLE[v]["color"]
        ax.barh(yi, reg[v], color=c, hatch=HATCH[v], edgecolor="white", linewidth=0.3)
        ax.barh(yi, pay[v], left=reg[v], color=c, alpha=0.45, hatch=HATCH[v], edgecolor="white", linewidth=0.3)
        tot = reg[v] + pay[v]
        vb = 1.0 if v == "B" else ratio.get((v, "B"), np.nan)
        vb2 = 1.0 if v == "B2" else ratio.get((v, "B2"), np.nan)
        ax.text(tot + 2, yi, f"{tot*1000:,.0f}   x{vb:.3f} vs B   x{vb2:.3f} vs B2", va="center", fontsize=6.5)
    ax.axvline(g.loc["B2", "session_mean"] / 1000, color=GREY, lw=0.6, ls=":")
    ax.set_yticks(y, VAR)
    ax.set_xlim(0, 420)
    ax.set_xlabel("Gas per session (thousands): register (solid) + pay to a known recipient (light)")
    ax.grid(axis="y", visible=False)
    ax.text(0.995, 1.02, "1,000 sessions per variant; ratios paired over 990 sessions; dotted line: B2",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=6, color=GREY)
    save(fig, "Fig_T2-01_gas_per_session", FIG)


def fig_t5_01():
    """Change in mean gas vs number of stored sessions, relative to 0 stored sessions; H4 bound +-0.5%."""
    df = pd.read_csv(RAW / "T5-01_gas.csv")
    panels = [("register_session", "new", "register"), ("pay_session", "new", "pay, new recipient"),
              ("pay_session", "overwrite", "pay, known recipient")]
    fig, axes = setup("double", height_ratio=0.30, ncols=3, sharey=True)
    for ax, (fn, st, title) in zip(axes, panels):
        d = df[(df.function == fn) & (df.state == st)]
        for v in VAR:
            m = d[d.contract == v].groupby("stored_sessions")["gas_used"].mean()
            ax.plot(range(len(m)), 100 * (m / m.iloc[0] - 1), color=STYLE[v]["color"], marker=STYLE[v]["marker"],
                    linestyle=STYLE[v]["ls"], label=v)
        ax.axhspan(-0.5, 0.5, color="#E5E7EB", alpha=0.5, lw=0)
        ax.set_xticks(range(3), ["0", "100", "1,000"])
        ax.set_xlabel("Stored sessions")
        ax.text(0.5, 0.97, title, transform=ax.transAxes, ha="center", va="top", fontsize=7)
        ax.set_ylim(-0.6, 0.6)
    axes[0].set_ylabel("Mean gas vs 0 stored (%)")
    axes[0].text(0.03, -0.56, "shaded: registered bound ±0.5%", fontsize=6, color=GREY, transform=axes[0].get_yaxis_transform())
    axes[2].legend(ncol=2, loc="lower right", fontsize=6)
    save(fig, "Fig_T5-01_gas_vs_state", FIG)


def fig_t2_01p():
    """Gas per session, unpacked vs packed layout, with the estimate written before the packed run."""
    g = pd.read_csv(TAB / "Tab_T2-01P_gas.csv").set_index("variant").loc[VAR]
    fig, ax = setup("double", height_ratio=0.34)
    y = np.arange(len(VAR))[::-1]
    h = 0.38
    for yi, v in zip(y, VAR):
        c = STYLE[v]["color"]
        ax.barh(yi + h / 2, g.loc[v, "session_unpacked"] / 1000, h, color=c, alpha=0.35, hatch=HATCH[v],
                edgecolor="white", linewidth=0.3)
        ax.barh(yi - h / 2, g.loc[v, "session_packed"] / 1000, h, color=c, hatch=HATCH[v], edgecolor="white",
                linewidth=0.3)
        ax.plot(g.loc[v, "estimate_session_packed"] / 1000, yi - h / 2, marker="|", color="black", markersize=9,
                markeredgewidth=1.2)
        ax.text(g.loc[v, "session_unpacked"] / 1000 + 2, yi + h / 2, f"{g.loc[v, 'session_unpacked']:,.0f}",
                va="center", fontsize=6, color=GREY)
        ax.text(g.loc[v, "session_packed"] / 1000 + 2, yi - h / 2,
                f"{g.loc[v, 'session_packed']:,.0f}  (-{g.loc[v, 'saving_pct']:.1f}%)", va="center", fontsize=6.5)
    ax.set_yticks(y, VAR)
    ax.set_xlim(0, 320)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Gas per session (thousands): unpacked (light, upper) vs packed (solid, lower); "
                  "| = estimate made before the run")
    ax.text(0.995, 1.02, f"paired over {int(g['pairs'].min())} sessions per variant", transform=ax.transAxes,
            ha="right", va="bottom", fontsize=6, color=GREY)
    save(fig, "Fig_T2-01P_packing", FIG)


if __name__ == "__main__":
    fig_t1_03()
    fig_t2_01_matrix()
    fig_t2_01_gas()
    fig_t5_01()
    if (TAB / "Tab_T2-01P_gas.csv").exists():
        fig_t2_01p()
