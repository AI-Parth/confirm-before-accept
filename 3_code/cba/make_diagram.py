"""Flow diagram of DART (left) beside CBA (right) for the Architecture slide and the report.

python make_diagram.py   ->  results/fig_architecture.png
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

import config

INK = "#1f2937"
NT = "#dbeafe"      # NoThink stage
TH = "#fde68a"      # Think stage
OK = "#bbf7d0"      # cheap exit
NEW = "#f5d0fe"     # CBA's addition
DEC = "#ffffff"
ARROW = "→"


def box(ax, x, y, w, h, text, fc, bold=False, fs=10.5, lw=1.2):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=fc, ec=INK, lw=lw))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, color=INK, weight="bold" if bold else "normal")


def arrow(ax, p, q):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=13, lw=1.3, color=INK,
                                 shrinkA=2, shrinkB=2))


def label(ax, x, y, t):
    ax.text(x, y, t, fontsize=9.5, style="italic", color=INK, ha="center", va="center")


def main():
    fig, ax = plt.subplots(figsize=(12, 6.2))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 6.2)
    ax.axis("off")

    # ---------------- DART (left)
    cx = 2.6
    ax.text(cx, 5.95, "DART (Stage 1)", ha="center", fontsize=13, weight="bold", color=INK)
    box(ax, cx, 5.25, 3.4, 0.62, f"Query q  {ARROW}  2 NoThink drafts\n(T=0.6) {ARROW} answers $a_1, a_2$", NT)
    box(ax, cx, 4.05, 2.2, 0.62, r"$a_1 \equiv a_2$ ?", DEC, bold=True)
    box(ax, cx - 1.25, 2.55, 1.9, 0.62, "Accept $a_D$\n(no thinking)", OK)
    box(ax, cx + 1.25, 2.55, 1.9, 0.62, f"Think to\ncompletion {ARROW} $a_T$", TH)
    arrow(ax, (cx, 4.94), (cx, 4.36))
    arrow(ax, (cx - 0.5, 3.74), (cx - 1.1, 2.86))
    label(ax, cx - 1.05, 3.35, "yes")
    arrow(ax, (cx + 0.5, 3.74), (cx + 1.1, 2.86))
    label(ax, cx + 1.05, 3.35, "no")
    ax.text(cx - 1.25, 1.65, "False accept: both drafts\nagree on a wrong answer\n" + r"that thinking would fix, $P(A, \neg D, T)$",
            ha="center", va="center", fontsize=9.5, color="#b91c1c")

    ax.plot([5.35, 5.35], [0.3, 6.0], color="#d1d5db", lw=1)

    # ---------------- CBA (right)
    cx = 8.55
    mx = 7.95  # column of the confirmation path
    ax.text(cx, 5.95, "Confirm-Before-Accept (ours)", ha="center", fontsize=13, weight="bold", color=INK)
    box(ax, cx, 5.25, 3.4, 0.62, f"Query q  {ARROW}  2 NoThink drafts\n{ARROW} answers $a_1, a_2$", NT)
    box(ax, cx, 4.05, 2.2, 0.62, r"$a_1 \equiv a_2$ ?", DEC, bold=True)
    box(ax, 10.85, 4.05, 1.85, 0.62, f"Think to\ncompletion {ARROW} $a_T$", TH)
    box(ax, mx, 2.85, 3.2, 0.66, "Think b tokens (blind: the\nprefix never sees the drafts)", NEW, lw=1.8)
    box(ax, mx, 1.85, 3.2, 0.66, f"Probe: </think> + answer prefix\n{ARROW} trial answer " + r"$\hat{a}_b$", NEW, lw=1.8)
    box(ax, mx, 0.75, 1.75, 0.56, r"$\hat{a}_b \equiv a_D$ ?", DEC, bold=True)
    box(ax, 6.0, 0.75, 1.2, 0.56, "Accept $a_D$", OK)
    box(ax, 10.45, 0.75, 2.1, 0.56, f"Continue thinking\n{ARROW} $a_T$", TH)
    arrow(ax, (cx, 4.94), (cx, 4.36))
    arrow(ax, (cx + 1.1, 4.05), (9.92, 4.05))
    label(ax, 9.79, 4.3, "no")
    arrow(ax, (cx - 0.35, 3.74), (mx + 0.2, 3.18))
    label(ax, mx + 0.6, 3.48, "yes")
    arrow(ax, (mx, 2.52), (mx, 2.18))
    arrow(ax, (mx, 1.52), (mx, 1.03))
    arrow(ax, (mx - 0.875, 0.75), (6.62, 0.75))
    label(ax, 6.85, 0.98, "yes")
    arrow(ax, (mx + 0.875, 0.75), (9.4, 0.75))
    label(ax, 9.1, 0.98, "no")
    ax.text(11.9, 2.35, f"b = 0  {ARROW}  DART\nb = L  {ARROW}  always-think",
            ha="right", va="center", fontsize=10, color="#6b21a8", weight="bold")

    fig.tight_layout()
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = config.RESULTS_DIR / "fig_architecture.png"
    fig.savefig(out, dpi=220)
    print(out)


if __name__ == "__main__":
    main()
