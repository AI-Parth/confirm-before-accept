"""Stage 7: tables, plots, significance tests. Run simulate.py first.

python analyse.py --model qwen3-1.7b --dataset calib --pilot-report      # Section 8 table
python analyse.py --model qwen3-1.7b --dataset calib --choose-b          # b selection rule
python analyse.py --model qwen3-1.7b --dataset math500 --b 512           # full analysis + figures
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

import config
from data import load_cache, load_dataset_rows

PAPER = {  # DART paper, MATH-500 (plan §2; verify against the paper before citing)
    "qwen3-0.6b": dict(AT=56.0, NT=38.5, DART=54.0),
    "qwen3-1.7b": dict(AT=65.5, NT=52.5, DART=58.0),
}


def stem(model, dataset, pilot=False):
    return f"{model}_{dataset}{'_pilot' if pilot else ''}"


def load(model, dataset, pilot=False):
    s = stem(model, dataset, pilot)
    R = config.RESULTS_DIR
    return (pd.read_csv(R / f"{s}_perq.csv", dtype={"param": str}, keep_default_na=False),
            pd.read_csv(R / f"{s}_summary.csv", dtype={"param": str}, keep_default_na=False),
            pd.read_csv(R / f"{s}_confirm.csv"))


# ------------------------------------------------------------------ statistics

def mcnemar_exact(a: np.ndarray, b: np.ndarray):
    """Exact McNemar on paired 0/1 vectors. Returns (b_only, a_only, p)."""
    from scipy.stats import binomtest
    n01 = int(((a == 0) & (b == 1)).sum())
    n10 = int(((a == 1) & (b == 0)).sum())
    n = n01 + n10
    p = 1.0 if n == 0 else binomtest(n10, n, 0.5).pvalue
    return n10, n01, p


def bootstrap_ci(x: np.ndarray, n=config.BOOTSTRAP_RESAMPLES, seed=config.GLOBAL_SEED):
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(x), size=(n, len(x)))
    m = x[idx].mean(axis=1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def vec(perq, method, param, rep):
    d = perq[(perq.method == method) & (perq.param == param) & (perq.rep == rep)].sort_values("id")
    return d


# ------------------------------------------------------------------ section 8 pilot report

def loop_flag(think_ids, n=20, min_rep=3):
    """Trace 'loops' if its final n-gram occurs >= min_rep times in the last 1,500 tokens."""
    t = think_ids[-1500:]
    if len(t) < n * min_rep:
        return False
    tail = tuple(t[-n:])
    cnt = sum(1 for i in range(len(t) - n + 1) if tuple(t[i:i + n]) == tail)
    return cnt >= min_rep


def pilot_report(model, dataset="calib"):
    perq, summ, conf = load(model, dataset, pilot=True)
    rd = config.RUNS_DIR / model / dataset
    ids = set(perq.id.unique())
    think = {k: v for k, v in load_cache(rd / "think.jsonl").items() if k in ids}
    timings = []
    if (rd / "timings.jsonl").exists():
        timings = [json.loads(l) for l in open(rd / "timings.jsonl")]

    def acc(m, p=""):
        r = summ[(summ.method == m) & (summ.param == p)]
        return r.acc.iloc[0], r.acc_std.iloc[0]
    at, _ = acc("AT")
    nt, nt_sd = acc("NT")
    dart, dart_sd = acc("DART", "K=2")
    c0 = conf[(conf.variant == "blind")]
    c01 = c0[c0.pair == 1] if c0.pair.dtype != object else c0[c0.pair == "01"]
    lines = []
    lines.append(f"## Pilot ({model}, {len(ids)} calibration problems)\n")
    lines.append("| Quantity | Value |\n|---|---|")
    lines.append(f"| AT accuracy | {at:.1f} |")
    lines.append(f"| NT accuracy (mean ± sd over 3 seeds) | {nt:.1f} ± {nt_sd:.1f} |")
    lines.append(f"| DART K=2 accuracy (mean ± sd over 3 pairs) | {dart:.1f} ± {dart_sd:.1f} |")
    lines.append(f"| DART − AT | {dart - at:+.1f} |")
    agg = c0.groupby("b").mean(numeric_only=True)
    first = agg.iloc[0]
    lines.append(f"| Accept rate P(A) (mean over pairs) | {first.accept_rate:.3f} |")
    lines.append(f"| π0 = P(D given A) | {first.pi0:.3f} |")
    lines.append(f"| Four-cell on accepts, pair 01: D∧T / D∧¬T / ¬D∧T / ¬D∧¬T | "
                 f"{int(c01.iloc[0].A_D_T)} / {int(c01.iloc[0].A_D_notT)} / "
                 f"{int(c01.iloc[0].A_notD_T)} / {int(c01.iloc[0].A_notD_notT)} |")
    nth = np.array([t["n_think_tokens"] for t in think.values()])
    capped = np.mean([t["truncated"] for t in think.values()])
    loops = np.mean([loop_flag(t["think_token_ids"]) for t in think.values()])
    lines.append(f"| Mean thinking length (tokens) | {nth.mean():.0f} (median {np.median(nth):.0f}) |")
    lines.append(f"| Traces hitting the 4,096 cap | {capped:.1%} |")
    lines.append(f"| Traces with repetition loops | {loops:.1%} |")
    for t in timings:
        lines.append(f"| Throughput, {t['stage']} ({t['backend']}, {t['gpu']}) | "
                     f"{t['tokens'] / max(t['seconds'], 1e-9):.0f} tok/s ({t['n']} items, {t['seconds']:.0f}s) |")
    lines.append("\n### Confirmation by checkpoint (blind, mean over 3 pairs)\n")
    lines.append("| b | u_b | v_b | u_b / v_b | π_b | confirm rate | CBA acc | CBA tokens |\n|---|---|---|---|---|---|---|---|")
    for b, r in agg.iterrows():
        s = summ[(summ.method == "CBA-blind") & (summ.param == f"b={b}")]
        lines.append(f"| {b} | {r.u_b:.3f} | {r.v_b:.3f} | {r.u_b / r.v_b if r.v_b > 0 else float('inf'):.2f} | "
                     f"{r.pi_b:.3f} | {r.confirm_rate:.3f} | {s.acc.iloc[0]:.1f} | {s.tokens.iloc[0]:.0f} |")
    at_tok = summ[summ.method == "AT"].tokens.iloc[0]
    dart_tok = summ[(summ.method == "DART") & (summ.param == "K=2")].tokens.iloc[0]
    lines.append(f"\nReference tokens: AT {at_tok:.0f}, DART {dart_tok:.0f}.")
    # decision rule
    ratio = (agg.u_b / agg.v_b.replace(0, np.nan)).fillna(np.inf)
    gap = at - dart
    dart_se = dart_sd / np.sqrt(3)
    early = (ratio[ratio.index <= 512] >= 3).any()
    rows_hit = []
    if gap <= 0:
        rows_hit.append("Row 4 (DART not below AT): rerun pilot at 8,192 cap, then 0.6B; if still no gap, stop and discuss.")
    elif gap >= 3 and early:
        rows_hit.append("Row 1 (GO): DART >= 3 points below AT and u_b/v_b >= 3 at some b <= 512.")
    elif gap >= 3 and (ratio >= 3).any():
        rows_hit.append("Row 2 (GO, small savings): DART below AT; u_b/v_b reaches 3 only at b >= 1,024.")
    else:
        rows_hit.append(f"No row matches exactly: DART is {gap:.1f} points below AT (< 3; sd over pairs {dart_sd:.1f}), "
                        f"so the paper's gap is not clearly reproduced -> nearest rule is Row 4 (rerun at 8,192 cap).")
    if (ratio < 2).all():
        rows_hit.append("Row 3: u_b/v_b < 2 everywhere -> cross-mode error correlation is the finding.")
    if capped > 0.15 or loops > 0.15:
        rows_hit.append(f"Row 5: {capped:.0%} of traces hit the cap and {loops:.1%} loop (> 15% combined) -> plan says "
                        "switch thinking to T=0.6; if the cause is the cap rather than loops, raising the cap is the remedy.")
    dec = " ".join(rows_hit)
    lines.append(f"\n**Rule-based reading (plan §8):** {dec}")
    md = "\n".join(lines)
    out = config.RESULTS_DIR / f"{stem(model, dataset, True)}_report.md"
    out.write_text(md, encoding="utf-8")
    print(md)


# ------------------------------------------------------------------ b selection (calibration only)

def _pick(summ, method, at, key, order):
    """Plan rule applied to any one-parameter method: the cheapest setting whose calibration
    accuracy is within 1 point of AT (if none qualifies, the most accurate one)."""
    c = summ[summ.method == method].copy()
    c["k"] = c.param.str.split("=").str[1].astype(float)
    c = c.sort_values("k", ascending=(order == "asc"))
    ok = c[c.acc >= at - 1.0]
    pick = ok.sort_values("tokens").iloc[0] if len(ok) else c.sort_values("acc").iloc[-1]
    return pick, c, len(ok) > 0


def choose_b(model, dataset="calib"):
    assert dataset != "math500", "never choose b on MATH-500"
    _, summ, _ = load(model, dataset)
    at = summ[summ.method == "AT"].acc.iloc[0]
    # CBA: plan §8 — smallest b whose calibration accuracy is within 1 point of AT
    c = summ[summ.method == "CBA-blind"].copy()
    c["b"] = c.param.str.slice(2).astype(int)
    c = c.sort_values("b")
    ok = c[c.acc >= at - 1.0]
    b = int(ok.b.iloc[0]) if len(ok) else int(c.b.iloc[-1])
    print(c[["b", "acc", "tokens", "think_tokens"]].round(2).to_string(index=False))
    print(f"\nAT acc {at:.2f}. CBA: smallest b within 1 point of AT: {b}" + ("" if len(ok) else " (none qualified; largest b)"))
    # baselines with a free parameter get the same treatment, so CBA has no tuning advantage
    for m in ["ConfGate", "FixedBudget"]:
        pick, _, qual = _pick(summ, m, at, "k", "asc")
        print(f"{m}: {pick.param} (acc {pick.acc:.2f}, tokens {pick.tokens:.0f})" + ("" if qual else " (none within 1 pt; most accurate)"))
    return b


# ------------------------------------------------------------------ full analysis

# Okabe-Ito subset, validated with the dataviz palette checker; every series also has its own marker
# and a direct label, so identity never rests on colour alone.
PAL = dict(blind="#0072B2", seq="#009E73", informed="#E69F00", informed256="#D55E00", ref="#4D4D4D", base="#9A9A9A")
NICE = {"qwen3-1.7b": "Qwen3-1.7B", "qwen3-0.6b": "Qwen3-0.6B"}


def _style_ax(ax):
    ax.grid(alpha=0.25, lw=0.6)
    for sp in ["top", "right"]:
        ax.spines[sp].set_visible(False)
    ax.tick_params(labelsize=8)


def _curve(summ, method):
    g = summ[(summ.method == method) & summ.param.str.startswith("b=")].copy()
    g["k"] = g.param.str.slice(2).astype(int)
    return g.sort_values("k")


def fig1_pareto(summ, model, path, b):
    """Two panels: the whole frontier (baselines), and a zoom on the high-accuracy corner (CBA vs DART/AT)."""
    import matplotlib.pyplot as plt
    get = lambda m, p="": summ[(summ.method == m) & (summ.param == p)]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4), gridspec_kw=dict(width_ratios=[1, 1.25]))
    # (a) full range
    fb = _curve(summ, "FixedBudget")
    a1.plot(fb.tokens, fb.acc, "-", color=PAL["base"], lw=1.5, marker="o", ms=3, label="Fixed budget (s1-style)")
    pts = [("NT", "", "v", "NoThink"), ("NT-maj", "K=5", "^", "NoThink maj. K=5"), ("DEER-style", "", "D", "DEER-style"),
           ("Dynasor-style", "", "P", "Dynasor-style"), ("AT", "", "s", "Always-think"), ("DART", "K=2", "o", "DART K=2")]
    for m, p, mk, lab in pts:
        r = get(m, p)
        if r.empty:
            continue
        col = PAL["ref"] if m in ("AT", "DART") else PAL["base"]
        a1.scatter(r.tokens, r.acc, marker=mk, s=40, color=col, zorder=3, edgecolor="white", lw=0.8)
        off = {"AT": (-30, 7), "DART": (-62, 5), "NT-maj": (-40, -13), "DEER-style": (6, 4)}.get(m, (5, 4))
        a1.annotate(lab, (r.tokens.iloc[0], r.acc.iloc[0]), xytext=off,
                    textcoords="offset points", fontsize=7.5, color="#333")
    a1.set_xlim(right=at_tok * 1.08 if (at_tok := get("AT").tokens.iloc[0]) else None)
    a1.set_xlabel("Mean generated tokens per question", fontsize=9)
    a1.set_ylabel("Accuracy (%)", fontsize=9)
    a1.set_title("(a) all methods", fontsize=10, loc="left")
    _style_ax(a1)
    # (b) zoom
    at, dart = get("AT").iloc[0], get("DART", "K=2").iloc[0]
    for key, m, mk, lab in [("blind", "CBA-blind", "o", "CBA blind (single $b$)"),
                            ("seq", "CBA-blind-seq", "s", "CBA blind, sequential"),
                            ("informed256", "CBA-informed256", "^", "CBA informed, min. 256")]:
        g = _curve(summ, m)
        if g.empty:
            continue
        a2.plot(g.tokens, g.acc, "-", color=PAL[key], lw=1.8, marker=mk, ms=5, label=lab, zorder=2)
        sel = g[g.k == b]
        if key == "blind" and not sel.empty:
            a2.scatter(sel.tokens, sel.acc, s=140, facecolor="none", edgecolor=PAL[key], lw=1.5, zorder=4)
            a2.annotate(f"chosen $b$={b}", (sel.tokens.iloc[0], sel.acc.iloc[0]), xytext=(4, -16),
                        textcoords="offset points", fontsize=7.5, color="#333", ha="left")
    inf = get("CBA-informed", f"b={b}")
    if not inf.empty:
        a2.scatter(inf.tokens, inf.acc, marker="X", s=60, color=PAL["informed"], zorder=3, label="CBA informed (plan prefill)",
                   edgecolor="white", lw=0.8)
    for r, lab, mk in [(at, "Always-think", "s"), (dart, "DART K=2", "o")]:
        a2.errorbar(r.tokens, r.acc, yerr=r.acc_std if r.n_reps > 1 else None, fmt=mk, color=PAL["ref"], ms=7,
                    capsize=3, zorder=5, mec="white")
        a2.annotate(lab, (r.tokens, r.acc), xytext=(-72, 8) if lab == "Always-think" else (6, 5),
                    textcoords="offset points", fontsize=8, color="#222")
    a2.axhline(at.acc, color=PAL["ref"], lw=0.8, ls=":", zorder=1)
    a2.axvline(at.tokens, color=PAL["ref"], lw=0.8, ls=":", zorder=1)
    lo = min(dart.acc - dart.acc_std, summ[summ.method.str.startswith("CBA")].acc.min()) - 1
    a2.set_ylim(lo, at.acc + 2)
    a2.set_xlabel("Mean generated tokens per question", fontsize=9)
    a2.set_title("(b) zoom: CBA against DART and always-think", fontsize=10, loc="left")
    a2.legend(fontsize=7.5, frameon=False, loc="lower right")
    _style_ax(a2)
    fig.suptitle(f"{NICE.get(model, model)} on MATH-500", fontsize=11, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def fig2_confirm(conf, path):
    """u_b and v_b against b, one colour per confirmation arm (pair (0,1) where informed arms exist)."""
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), sharex=True)
    arms = [("blind", "o", "blind"), ("informed", "X", "informed (plan prefill)"), ("informed256", "^", "informed, min. 256")]
    for ax, col, title in [(axes[0], "u_b", "(a) true-confirm rate $u_b = P(C_b\\mid A, D)$"),
                           (axes[1], "v_b", "(b) false-confirm rate $v_b = P(C_b\\mid A, \\neg D)$")]:
        for v, mk, lab in arms:
            g = conf[conf.variant == v]
            if g.empty:
                continue
            a = g.groupby("b").mean(numeric_only=True)
            ax.plot(a.index, a[col], "-", color=PAL[v], marker=mk, ms=5, lw=1.8, label=lab)
        ax.set_xscale("log", base=2)
        ax.set_ylim(-0.03, 1.05)
        ax.set_xlabel("Thinking prefix $b$ (tokens)", fontsize=9)
        ax.set_title(title, fontsize=9.5, loc="left")
        _style_ax(ax)
    axes[0].legend(fontsize=7.5, frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def full_analysis(model, dataset, b):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    perq, summ, conf = load(model, dataset)
    R = config.RESULTS_DIR
    s = stem(model, dataset)

    # significance
    rows = []
    for rep in ["r0", "r1", "r2"]:
        cba = vec(perq, "CBA-blind", f"b={b}", rep)
        for ref_m, ref_p, ref_rep in [("DART", "K=2", rep), ("AT", "", "-")]:
            ref = vec(perq, ref_m, ref_p, ref_rep)
            if len(cba) == 0 or len(ref) == 0:
                continue
            w, l, p = mcnemar_exact(ref.correct.values, cba.correct.values)
            rows.append(dict(comparison=f"CBA b={b} vs {ref_m}", rep=rep, cba_only=l, ref_only=w, p=p,
                             cba_acc=cba.correct.mean() * 100, ref_acc=ref.correct.mean() * 100))
    sig = pd.DataFrame(rows)
    sig.to_csv(R / f"{s}_mcnemar.csv", index=False)

    # bootstrap CIs (replicate r0 or the single replicate)
    ci_rows = []
    for (m, p), g in perq.groupby(["method", "param"]):
        rep = "r0" if "r0" in set(g.rep) else g.rep.iloc[0]
        d = g[g.rep == rep]
        lo, hi = bootstrap_ci(d.correct.values.astype(float))
        tlo, thi = bootstrap_ci(d.tokens.values.astype(float))
        ci_rows.append(dict(method=m, param=p, rep=rep, acc=d.correct.mean() * 100, acc_lo=lo * 100, acc_hi=hi * 100,
                            tokens=d.tokens.mean(), tok_lo=tlo, tok_hi=thi))
    ci = pd.DataFrame(ci_rows)
    ci.to_csv(R / f"{s}_bootstrap.csv", index=False)

    fig1_pareto(summ, model, R / f"{s}_fig1_pareto.png", b)
    fig2_confirm(conf, R / f"{s}_fig2_confirm.png")

    # Table 3: four-cell DART accepts vs CBA confirms at b
    t3 = conf[(conf.variant == "blind") & (conf.b == b)]
    t3.to_csv(R / f"{s}_table3_fourcell.csv", index=False)
    # Table 4: blind vs informed
    t4 = conf[conf.b.isin(config.GRID)].groupby(["variant", "b"]).mean(numeric_only=True)[["u_b", "v_b", "pi_b", "confirm_rate"]]
    t4.to_csv(R / f"{s}_table4_blind_informed.csv")
    # Table 5: reproduction
    if model in PAPER and dataset == "math500":
        get = lambda m, p="": summ[(summ.method == m) & (summ.param == p)].acc.iloc[0]
        t5 = pd.DataFrame([dict(method=k, ours=get(k, "K=2" if k == "DART" else ""), paper=v)
                           for k, v in PAPER[model].items()])
        t5.to_csv(R / f"{s}_table5_repro.csv", index=False)
        print(t5.to_string(index=False))
    print(sig.round(4).to_string(index=False))
    print(f"wrote figures and tables to {R}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=config.MAIN_MODEL)
    ap.add_argument("--dataset", default="calib")
    ap.add_argument("--pilot-report", action="store_true")
    ap.add_argument("--choose-b", action="store_true")
    ap.add_argument("--b", type=int, default=None)
    args = ap.parse_args()
    if args.pilot_report:
        pilot_report(args.model, args.dataset)
    elif args.choose_b:
        choose_b(args.model, args.dataset)
    else:
        assert args.b is not None, "--b required (fixed on calibration)"
        full_analysis(args.model, args.dataset, args.b)


if __name__ == "__main__":
    main()
