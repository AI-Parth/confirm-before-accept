"""Stage 6: offline policy simulator over the JSONL caches. Pure Python, no GPU.

Every policy maps a question to (answer, total_generated_tokens, thinking_tokens).
Outputs (results/):
    {model}_{dataset}_perq.csv      one row per (method, param, replicate, question)
    {model}_{dataset}_summary.csv   accuracy / tokens per (method, param), mean+std over replicates
    {model}_{dataset}_confirm.csv   u_b, v_b, pi_b, four-cell counts per (variant, b, pair)

python simulate.py --model qwen3-1.7b --dataset calib
"""
from __future__ import annotations

import argparse
import math
from collections import Counter
from types import SimpleNamespace as NS

import config
from data import load_cache, load_dataset_rows
from equiv import is_equiv

# ============================================================================ loading


def _probe_ns(p):
    lps = p.get("token_logprobs", [])[: p["n_tokens"]]
    gm = math.exp(sum(lps) / len(lps)) if lps else 0.0
    return NS(b_requested=p["b_requested"], b_actual=p["b_actual"], trial_answer=p["trial_answer"],
              n_tokens=p["n_tokens"], n_generated=p.get("n_generated", p["n_tokens"]),
              geo_prob=gm, closed=p.get("closed", True))


# informed-confirmation ablation arms: plan prefill as specified, and the same prefill with
# </think> forbidden for the first 256 generated tokens (see DEVIATIONS.md)
INFORMED_VARIANTS = {"informed": "informed.jsonl", "informed256": "informed_min256.jsonl"}


def load_questions(model: str, dataset: str, ids=None):
    rd = config.RUNS_DIR / model / dataset
    gold = {r["id"]: r for r in load_dataset_rows(dataset)}
    drafts_raw = load_cache(rd / "drafts.jsonl", lambda r: (r["id"], r["seed"]))
    think = load_cache(rd / "think.jsonl")
    probes_raw = load_cache(rd / "probes.jsonl", lambda r: (r["id"], r["b_requested"]))
    informed = {v: load_cache(rd / f) for v, f in INFORMED_VARIANTS.items()}

    drafts, probes = {}, {}
    for (qid, s), d in drafts_raw.items():
        span = d.get("answer_span_logprobs") or []
        drafts.setdefault(qid, {})[s] = NS(answer=d["answer"], n_tokens=d["n_tokens"],
                                           min_span_prob=math.exp(min(span)) if span else 0.0,
                                           truncated=d.get("truncated", False))
    for (qid, b), p in probes_raw.items():
        probes.setdefault(qid, {})[b] = _probe_ns(p)

    qs = []
    for qid, t in think.items():
        if ids is not None and qid not in ids:
            continue
        if qid not in gold or len(drafts.get(qid, {})) < len(config.DRAFT_SEEDS):
            continue
        g = gold[qid]["answer"]
        q = NS(id=qid, gold=g, level=gold[qid].get("level"), drafts=drafts[qid],
               think=NS(answer=t["answer"], n_think_tokens=t["n_think_tokens"],
                        n_answer_tokens=t["n_answer_tokens"], truncated=t["truncated"]),
               probes=probes.get(qid, {}), inf={})
        for v, cache in informed.items():
            if qid in cache:
                inf = cache[qid]
                q.inf[v] = NS(draft_answer_shown=inf["draft_answer_shown"],
                              think=NS(answer=inf["answer"], n_think_tokens=inf["n_think_tokens"],
                                       n_answer_tokens=inf["n_answer_tokens"], truncated=inf["truncated"]),
                              probes={p["b_requested"]: _probe_ns(p) for p in inf.get("probes", [])})
        q.informed = q.inf.get("informed")
        qs.append(q)
    return qs


# ============================================================================ helpers

def full_cost(th):
    return th.n_think_tokens + th.n_answer_tokens


def majority(answers):
    """Most common answer under is_equiv; ties -> earliest cluster. None answers ignored."""
    clusters = []  # [rep, count, first_index]
    for i, a in enumerate(answers):
        if a is None:
            continue
        for c in clusters:
            if is_equiv(a, c[0]):
                c[1] += 1
                break
        else:
            clusters.append([a, 1, i])
    if not clusters:
        return None, 0
    best = max(clusters, key=lambda c: (c[1], -c[2]))
    return best[0], best[1]


def all_agree(answers):
    return all(a is not None for a in answers) and all(is_equiv(answers[0], a) for a in answers[1:])


# ============================================================================ policies
# each returns (answer, total_tokens, think_tokens)

def always_think(q, **_):
    return q.think.answer, full_cost(q.think), q.think.n_think_tokens


def nothink(q, seed=0, **_):
    d = q.drafts[seed]
    return d.answer, d.n_tokens, 0


def nothink_majority(q, seeds=(0, 1, 2), **_):
    ds = [q.drafts[s] for s in seeds]
    a, _ = majority([d.answer for d in ds])
    return a, sum(d.n_tokens for d in ds), 0


def dart(q, seeds=(0, 1), **_):
    ds = [q.drafts[s] for s in seeds]
    cost = sum(d.n_tokens for d in ds)
    if all_agree([d.answer for d in ds]):
        return ds[0].answer, cost, 0
    return q.think.answer, cost + full_cost(q.think), q.think.n_think_tokens


def confidence_gate(q, seeds=(0, 1), threshold=0.9, **_):
    ds = [q.drafts[s] for s in seeds]
    cost = sum(d.n_tokens for d in ds)
    if all_agree([d.answer for d in ds]) and min(d.min_span_prob for d in ds) >= threshold:
        return ds[0].answer, cost, 0
    return q.think.answer, cost + full_cost(q.think), q.think.n_think_tokens


def _checkpoints(q, probes, n_think, upto=None):
    return [b for b in config.GRID if (upto is None or b <= upto) and b < n_think and b in probes]


def fixed_budget(q, b=512, **_):
    if b >= q.think.n_think_tokens or b not in q.probes:
        return q.think.answer, full_cost(q.think), q.think.n_think_tokens
    p = q.probes[b]
    return p.trial_answer, p.b_actual + p.n_tokens, p.b_actual


def deer_style(q, threshold=config.DEER_THRESHOLD, **_):
    cost = 0
    for b in _checkpoints(q, q.probes, q.think.n_think_tokens):
        p = q.probes[b]
        cost += p.n_tokens
        if p.closed and p.geo_prob > threshold:
            return p.trial_answer, cost + p.b_actual, p.b_actual
    return q.think.answer, cost + full_cost(q.think), q.think.n_think_tokens


def dynasor_style(q, window=config.DYNASOR_WINDOW, **_):
    cost, hist = 0, []
    for b in _checkpoints(q, q.probes, q.think.n_think_tokens):
        p = q.probes[b]
        cost += p.n_tokens
        hist.append(p.trial_answer)
        if len(hist) >= window and all_agree(hist[-window:]):
            return p.trial_answer, cost + p.b_actual, p.b_actual
    return q.think.answer, cost + full_cost(q.think), q.think.n_think_tokens


def cba(q, pair=(0, 1), b=512, sequential=False, informed=False, **_):
    """Confirm-Before-Accept (plan §6). Blind: probes on the plain trace. Informed: probes on the
    trace whose thinking was prefilled with the agreed draft answer."""
    d1, d2 = q.drafts[pair[0]], q.drafts[pair[1]]
    cost = d1.n_tokens + d2.n_tokens
    if not is_equiv(d1.answer, d2.answer):                       # A = 0: escalate (blind trace)
        return q.think.answer, cost + full_cost(q.think), q.think.n_think_tokens
    a_D = d1.answer
    if informed:
        v = "informed" if informed is True else informed
        if v not in q.inf:
            raise KeyError(f"no {v} trace for {q.id}")
        th, probes = q.inf[v].think, q.inf[v].probes
    else:
        th, probes = q.think, q.probes
    grid = [c for c in config.GRID if c <= b] if sequential else [b]
    for c in grid:
        if c >= th.n_think_tokens or c not in probes:            # prefix is the whole trace
            break
        p = probes[c]
        cost += p.n_tokens
        if is_equiv(p.trial_answer, a_D):                        # C_b = 1: confirmed
            return a_D, cost + p.b_actual, p.b_actual
    return th.answer, cost + full_cost(th), th.n_think_tokens  # not confirmed: finish thinking


# ============================================================================ method table

CONF_THRESHOLDS = [0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 0.99]


def method_table(informed_variants=()):
    """[(method, param_label, fn, kwargs, replicate_label)]"""
    T = []
    T.append(("AT", "", always_think, {}, "-"))
    for i, (a, _) in enumerate(config.DART_PAIRS):
        T.append(("NT", "", nothink, dict(seed=a), f"r{i}"))
    for i, tr in enumerate(config.DART_TRIPLES):
        T.append(("NT-maj", "K=3", nothink_majority, dict(seeds=tr), f"r{i}"))
    T.append(("NT-maj", "K=5", nothink_majority, dict(seeds=(0, 1, 2, 3, 4)), "r0"))
    for i, pr in enumerate(config.DART_PAIRS):
        T.append(("DART", "K=2", dart, dict(seeds=pr), f"r{i}"))
    for i, tr in enumerate(config.DART_TRIPLES):
        T.append(("DART", "K=3", dart, dict(seeds=tr), f"r{i}"))
    for th in CONF_THRESHOLDS:
        for i, pr in enumerate(config.DART_PAIRS):
            T.append(("ConfGate", f"tau={th}", confidence_gate, dict(seeds=pr, threshold=th), f"r{i}"))
    for b in config.GRID:
        T.append(("FixedBudget", f"b={b}", fixed_budget, dict(b=b), "-"))
    T.append(("DEER-style", "", deer_style, {}, "-"))
    T.append(("Dynasor-style", "", dynasor_style, {}, "-"))
    for b in config.GRID:
        for i, pr in enumerate(config.DART_PAIRS):
            T.append(("CBA-blind", f"b={b}", cba, dict(pair=pr, b=b), f"r{i}"))
            T.append(("CBA-blind-seq", f"b={b}", cba, dict(pair=pr, b=b, sequential=True), f"r{i}"))
        for v in informed_variants:
            T.append((f"CBA-{v}", f"b={b}", cba, dict(pair=(0, 1), b=b, informed=v), "r0"))
            T.append((f"CBA-{v}-seq", f"b={b}", cba, dict(pair=(0, 1), b=b, informed=v, sequential=True), "r0"))
    return T


def available_variants(qs):
    """Informed arms present for every question whose seed pair (0,1) agrees."""
    agree = [q for q in qs if is_equiv(q.drafts[0].answer, q.drafts[1].answer)]
    return [v for v in INFORMED_VARIANTS if agree and all(v in q.inf for q in agree)]


def run_all(qs):
    import pandas as pd
    rows = []
    for method, param, fn, kw, rep in method_table(available_variants(qs)):
        for q in qs:
            a, tok, tt = fn(q, **kw)
            rows.append(dict(method=method, param=param, rep=rep, id=q.id,
                             correct=int(is_equiv(a, q.gold)), tokens=tok, think_tokens=tt))
    return pd.DataFrame(rows)


def summarise(perq):
    g = perq.groupby(["method", "param", "rep"]).agg(acc=("correct", "mean"), tokens=("tokens", "mean"),
                                                     think_tokens=("think_tokens", "mean")).reset_index()
    at_think = g[g.method == "AT"].think_tokens.iloc[0]
    s = g.groupby(["method", "param"]).agg(acc=("acc", "mean"), acc_std=("acc", "std"),
                                           tokens=("tokens", "mean"), tokens_std=("tokens", "std"),
                                           think_tokens=("think_tokens", "mean"), n_reps=("rep", "count")).reset_index()
    s["acc"] *= 100
    s["acc_std"] = (s["acc_std"] * 100).fillna(0)
    s["tokens_std"] = s["tokens_std"].fillna(0)
    s["think_reduction"] = 1 - s["think_tokens"] / at_think
    return s


# ============================================================================ diagnostics

def confirmation_stats(qs, informed=False):
    """Per (pair, b): accept rate P(A), pi0 = P(D|A), u_b, v_b, pi_b, and four-cell counts
    of (D, T) on accepted and on confirmed queries."""
    import pandas as pd
    out = []
    pairs = [(0, 1)] if informed else config.DART_PAIRS
    for pr in pairs:
        acc = []
        for q in qs:
            a1, a2 = q.drafts[pr[0]].answer, q.drafts[pr[1]].answer
            if is_equiv(a1, a2):
                acc.append(q)
        nA = len(acc)
        for b in config.GRID:
            cnt = Counter()
            for q in acc:
                a_D = q.drafts[pr[0]].answer
                th, probes = (q.inf[informed].think, q.inf[informed].probes) if informed else (q.think, q.probes)
                D = is_equiv(a_D, q.gold)
                T = is_equiv(th.answer, q.gold)
                if b >= th.n_think_tokens or b not in probes:
                    C = is_equiv(th.answer, a_D)   # prefix = whole trace: trial answer = a_T
                else:
                    C = is_equiv(probes[b].trial_answer, a_D)
                cnt[("A", D, T)] += 1
                if C:
                    cnt[("C", D, T)] += 1
                cnt[("D", D)] += 1
                cnt[("CD", D)] += int(C)
            nD, nnD = cnt[("D", True)], cnt[("D", False)]
            u = cnt[("CD", True)] / nD if nD else float("nan")
            v = cnt[("CD", False)] / nnD if nnD else float("nan")
            nC = cnt[("CD", True)] + cnt[("CD", False)]
            out.append(dict(
                variant=informed if informed else "blind", pair=f"{pr[0]}{pr[1]}", b=b,
                n=len(qs), accept_rate=nA / len(qs), pi0=nD / nA if nA else float("nan"),
                u_b=u, v_b=v, ratio=(u / v) if v and v > 0 else float("inf"),
                pi_b=cnt[("CD", True)] / nC if nC else float("nan"), confirm_rate=nC / nA if nA else float("nan"),
                A_D_T=cnt[("A", True, True)], A_D_notT=cnt[("A", True, False)],
                A_notD_T=cnt[("A", False, True)], A_notD_notT=cnt[("A", False, False)],
                C_D_T=cnt[("C", True, True)], C_D_notT=cnt[("C", True, False)],
                C_notD_T=cnt[("C", False, True)], C_notD_notT=cnt[("C", False, False)]))
    return pd.DataFrame(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=config.MAIN_MODEL, choices=list(config.MODELS))
    ap.add_argument("--dataset", default="calib")
    ap.add_argument("--pilot", action="store_true", help="restrict to pilot ids")
    ap.add_argument("--out-tag", default="")
    args = ap.parse_args()
    ids = None
    if args.pilot:
        ids = {r["id"] for r in load_dataset_rows(args.dataset) if r.get("pilot")}
    qs = load_questions(args.model, args.dataset, ids)
    print(f"[simulate] {len(qs)} complete questions")
    if not qs:
        return
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"{args.model}_{args.dataset}{'_pilot' if args.pilot else ''}{args.out_tag}"
    perq = run_all(qs)
    perq.to_csv(config.RESULTS_DIR / f"{stem}_perq.csv", index=False)
    summ = summarise(perq)
    summ.to_csv(config.RESULTS_DIR / f"{stem}_summary.csv", index=False)
    conf = confirmation_stats(qs)
    for v in available_variants(qs):
        conf = __import__("pandas").concat([conf, confirmation_stats(qs, informed=v)])
    conf.to_csv(config.RESULTS_DIR / f"{stem}_confirm.csv", index=False)
    import pandas as pd
    with pd.option_context("display.width", 200, "display.max_rows", 200):
        print(summ[summ.method.isin(["AT", "NT", "DART"]) |
                   (summ.method.str.startswith("CBA-blind") & summ.param.isin(["b=256", "b=512", "b=1024"]))]
              .round(3).to_string(index=False))


if __name__ == "__main__":
    main()
