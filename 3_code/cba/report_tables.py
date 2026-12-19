"""Write LaTeX tables / figure includes for the report from results/*.csv.

python report_tables.py --b qwen3-1.7b=1024 qwen3-0.6b=1024 [--tau qwen3-1.7b=0.9 ...]
Outputs into ../report/generated/: tab_main_{model}.tex, tab_repro.tex, tab_fourcell.tex,
tab_blind_informed.tex, fig_*.tex (and copies figures into ../report/figures/).
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import pandas as pd

import config
from analyse import PAPER

R = config.RESULTS_DIR
OUT = config.ROOT.parent / "report" / "generated"
FIG = config.ROOT.parent / "report" / "figures"
NICE = {"qwen3-1.7b": "Qwen3-1.7B", "qwen3-0.6b": "Qwen3-0.6B"}


def load(model, dataset):
    s = f"{model}_{dataset}"
    rd = lambda n: pd.read_csv(R / f"{s}_{n}.csv", dtype={"param": str}, keep_default_na=False)
    out = {"summary": rd("summary"), "confirm": pd.read_csv(R / f"{s}_confirm.csv")}
    for n in ["mcnemar", "bootstrap"]:
        if (R / f"{s}_{n}.csv").exists():
            out[n] = rd(n)
    return out


def row(summ, m, p=""):
    r = summ[(summ.method == m) & (summ.param == p)]
    return None if r.empty else r.iloc[0]


def fmt_acc(r):
    if r is None:
        return "--"
    return f"{r.acc:.1f}" + (f" $\\pm$ {r.acc_std:.1f}" if r.n_reps > 1 else "")


def main_table(model, b, tau, bfix, bseq=None):
    d = load(model, "math500")
    s = d["summary"]
    entries = [
        ("Always-think (AT)", "AT", ""), ("NoThink", "NT", ""), ("NoThink majority, $K{=}5$", "NT-maj", "K=5"),
        ("\\dart{} ($K{=}2$)", "DART", "K=2"), ("\\dart{} ($K{=}3$ unanimity)", "DART", "K=3"),
        (f"Confidence gate ($\\tau{{=}}{tau}$)", "ConfGate", f"tau={tau}"),
        (f"Fixed budget ($b{{=}}{bfix}$)", "FixedBudget", f"b={bfix}"),
        ("DEER-style", "DEER-style", ""), ("Dynasor-style", "Dynasor-style", ""),
        (f"\\textbf{{\\cba{{}} blind}} ($b{{=}}{b}$)", "CBA-blind", f"b={b}"),
        (f"\\cba{{}} blind, sequential ($b_{{\\max}}{{=}}{b}$)", "CBA-blind-seq", f"b={b}"),
        (f"\\cba{{}} informed ($b{{=}}{b}$)", "CBA-informed", f"b={b}"),
        (f"\\cba{{}} informed, min.\\ 256 ($b{{=}}{b}$)", "CBA-informed256", f"b={b}"),
    ]
    if bseq:
        entries.append((f"\\cba{{}} blind, sequential ($b_{{\\max}}{{=}}{bseq}$)$^\\dagger$", "CBA-blind-seq", f"b={bseq}"))
    lines = ["\\begin{tabular}{lrrr}", "\\toprule",
             "Method & Accuracy (\\%) & Tokens & Think-token red. \\\\", "\\midrule"]
    for name, m, p in entries:
        r = row(s, m, p)
        if r is None:
            continue
        lines.append(f"{name} & {fmt_acc(r)} & {r.tokens:,.0f} & {100 * r.think_reduction:.0f}\\% \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT / f"tab_main_{model}.tex").write_text("\n".join(lines), encoding="utf-8")


def repro_table(models):
    lines = ["\\begin{tabular}{lrrrrrr}", "\\toprule",
             " & \\multicolumn{3}{c}{Ours (8,192 cap)} & \\multicolumn{3}{c}{\\dart{} paper (16,384 cap)} \\\\",
             "\\cmidrule(lr){2-4}\\cmidrule(lr){5-7}",
             "Model & AT & NT & \\dart{} & AT & NT & \\dart{} \\\\", "\\midrule"]
    for m in models:
        try:
            s = load(m, "math500")["summary"]
        except FileNotFoundError:
            continue
        p = PAPER[m]
        lines.append(f"{NICE[m]} & {row(s, 'AT').acc:.1f} & {fmt_acc(row(s, 'NT'))} & {fmt_acc(row(s, 'DART', 'K=2'))} "
                     f"& {p['AT']:.1f} & {p['NT']:.1f} & {p['DART']:.1f} \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT / "tab_repro.tex").write_text("\n".join(lines), encoding="utf-8")


def fourcell_table(models, bs):
    lines = ["\\begin{tabular}{llrrrr}", "\\toprule",
             "Model & Set & $D\\wedge T$ & $D\\wedge\\neg T$ & $\\neg D\\wedge T$ & $\\neg D\\wedge\\neg T$ \\\\",
             "\\midrule"]
    for m in models:
        try:
            c = load(m, "math500")["confirm"]
        except FileNotFoundError:
            continue
        c = c[(c.variant == "blind") & (c.b == bs[m])]
        a = c.mean(numeric_only=True)
        lines.append(f"{NICE[m]} & \\dart{{}} accepts & {a.A_D_T:.1f} & {a.A_D_notT:.1f} & {a.A_notD_T:.1f} & {a.A_notD_notT:.1f} \\\\")
        lines.append(f" & \\cba{{}} confirms ($b{{=}}{bs[m]}$) & {a.C_D_T:.1f} & {a.C_D_notT:.1f} & {a.C_notD_T:.1f} & {a.C_notD_notT:.1f} \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT / "tab_fourcell.tex").write_text("\n".join(lines), encoding="utf-8")


def blind_informed_table(model):
    c = load(model, "math500")["confirm"]
    arms = [v for v in ["blind", "informed", "informed256"] if v in set(c.variant)]
    if len(arms) < 2:
        (OUT / "tab_blind_informed.tex").write_text("\\textit{Informed ablation not available.}", encoding="utf-8")
        return
    c = c[c.pair.astype(str).isin(["1", "01"])]
    name = {"blind": "blind", "informed": "inf.", "informed256": "inf.+256"}
    head = " & ".join(f"$u_b$ {name[v]}" for v in arms) + " & " + " & ".join(f"$v_b$ {name[v]}" for v in arms)
    lines = ["\\begin{tabular}{r" + "r" * 2 * len(arms) + "}", "\\toprule", f"$b$ & {head} \\\\", "\\midrule"]
    for b in config.GRID:
        xs = [c[(c.b == b) & (c.variant == v)] for v in arms]
        if any(x.empty for x in xs):
            continue
        xs = [x.iloc[0] for x in xs]
        cells = [f"{x.u_b:.2f}" for x in xs] + [f"{x.v_b:.2f}" for x in xs]
        lines.append(f"{b} & " + " & ".join(cells) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    (OUT / "tab_blind_informed.tex").write_text("\n".join(lines), encoding="utf-8")


def figures(models):
    FIG.mkdir(parents=True, exist_ok=True)
    for m in models:
        for f in ["fig1_pareto", "fig2_confirm"]:
            src = R / f"{m}_math500_{f}.png"
            if src.exists():
                shutil.copy(src, FIG / src.name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--b", nargs="+", required=True, help="model=b (fixed on calibration)")
    ap.add_argument("--tau", nargs="*", default=[], help="model=tau for the confidence gate (fixed on calibration)")
    ap.add_argument("--bseq", nargs="*", default=[], help="model=b_max for the post-hoc cost-aware sequential row")
    ap.add_argument("--bfix", nargs="*", default=[], help="model=b for the fixed-budget baseline (fixed on calibration)")
    a = ap.parse_args()
    bs = {k: int(v) for k, v in (x.split("=") for x in a.b)}
    taus = {k: v for k, v in (x.split("=") for x in a.tau)}
    bfix = {k: int(v) for k, v in (x.split("=") for x in a.bfix)}
    bseq = {k: int(v) for k, v in (x.split("=") for x in a.bseq)}
    OUT.mkdir(parents=True, exist_ok=True)
    models = list(bs)
    for m in models:
        main_table(m, bs[m], taus.get(m, "0.9"), bfix.get(m, 2048), bseq.get(m))
    repro_table(models)
    fourcell_table(models, bs)
    blind_informed_table(config.MAIN_MODEL)
    figures(models)
    print("wrote", sorted(p.name for p in OUT.glob("tab_*.tex")))


if __name__ == "__main__":
    main()
