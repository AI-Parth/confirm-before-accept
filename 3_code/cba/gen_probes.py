"""Stage 4: for every question and every checkpoint b < trace length, the trial answer.

Probe prompt (token ids, never re-tokenised):
    think_prompt_ids + think_token_ids[:b_actual] + ids('\\n</think>\\n\\nThe final answer is \\boxed{')
where b_actual is b cut back to the last token containing a newline (at or before b).
Greedy, 32 new tokens. Trial answer = text up to the brace matching the prefilled '\\boxed{'.

python gen_probes.py --model qwen3-1.7b --dataset calib --pilot --limit 10
"""
from __future__ import annotations

import argparse
import json
import time

import config
from backend import Backend, env_info, make_backend
from data import add_common_args, append_jsonl, done_keys, load_cache, select_rows
from equiv import _match_brace, extract_probe_answer


CUT_WINDOW = 64  # max tokens to cut back from b (see DEVIATIONS.md)


def boundary_positions(be: Backend, think_ids: list[int]):
    """Cut points i (prefix length): after a token containing a newline, and after a
    sentence-ending token followed by a space/newline token."""
    pieces = [p or "" for p in be.tok.convert_ids_to_tokens(think_ids)]
    nl, se = [], []
    for i, p in enumerate(pieces):
        if "Ċ" in p or "\n" in p:                        # byte-level BPE renders '\n' as 'Ċ'
            nl.append(i + 1)
        elif p.rstrip().endswith((".", "?", "!")) and i + 1 < len(pieces) and pieces[i + 1][:1] in ("Ġ", "Ċ"):
            se.append(i + 1)
    return nl, se


def _last_le(xs: list[int], b: int):
    import bisect
    k = bisect.bisect_right(xs, b)
    return xs[k - 1] if k > 0 else None


def cut_point(nl: list[int], se: list[int], b: int, window: int = CUT_WINDOW):
    """Last newline within `window` tokens before b, else last sentence end within the
    window, else b itself. Returns (b_actual, kind)."""
    x = _last_le(nl, b)
    if x is not None and b - x <= window:
        return x, "newline"
    y = _last_le(se, b)
    if y is not None and b - y <= window:
        return y, "sentence"
    return b, "hard"


def probe_plan(be: Backend, think_ids: list[int], n_think_tokens: int, grid=config.GRID):
    """[(b_requested, b_actual, cut_kind)] for checkpoints strictly inside the trace."""
    nl, se = boundary_positions(be, think_ids)
    return [(b, *cut_point(nl, se, b)) for b in grid if b < n_think_tokens and b < len(think_ids)]


def run_probes(be: Backend, jobs: list[tuple[str, list[int], list[int], int, int]]) -> list[dict]:
    """jobs: (id, think_prompt_ids, think_ids, b_requested, b_actual, cut_kind)."""
    suffix = be.encode(config.PROBE_SUFFIX)
    prompts = [p + t[:ba] + suffix for _, p, t, _, ba, _ in jobs]
    gens = be.generate(prompts, temperature=config.PROBE["temperature"],
                       max_tokens=config.PROBE["max_tokens"], logprobs=True)
    recs = []
    for (qid, _, _, br, ba, kind), g in zip(jobs, gens):
        # tokens up to and including the one that closes the brace = the answer span
        text = "".join(g.token_strs) if g.token_strs else g.text
        end = _match_brace(text, 0)
        n_ans, pos = len(g.token_ids), 0
        if end is not None and g.token_strs:
            for k, s in enumerate(g.token_strs):
                pos += len(s)
                if pos > end:
                    n_ans = k + 1
                    break
        recs.append(dict(
            id=qid, b_requested=br, b_actual=ba, cut_kind=kind, trial_text=g.text,
            trial_answer=extract_probe_answer(g.text),
            closed=end is not None,
            n_tokens=n_ans,                 # tokens through the closing brace (deployment cost)
            n_generated=len(g.token_ids),   # tokens actually generated here (cap 32)
            token_logprobs=[round(x, 5) for x in g.logprobs]))
    return recs


def main():
    ap = add_common_args(argparse.ArgumentParser())
    args = ap.parse_args()
    rows = select_rows(args.dataset, args.limit, args.pilot, args.shard)
    rd = config.run_dir(args.model, args.dataset + args.tag)
    think = load_cache(rd / "think.jsonl")
    missing = [r["id"] for r in rows if r["id"] not in think]
    if missing:
        print(f"[probes] WARNING: {len(missing)} questions have no think trace yet; skipping them")
    out = rd / "probes.jsonl"
    done = done_keys(out, lambda r: (r["id"], r["b_requested"]))
    be = None
    t0, ntok, nprobe = time.time(), 0, 0
    qs = [r for r in rows if r["id"] in think]
    for c in range(0, len(qs), args.chunk):
        chunk = qs[c:c + args.chunk]
        jobs = []
        for r in chunk:
            th = think[r["id"]]
            if be is None:
                be = make_backend(args.model, args.backend)
                (rd / "env_probes.json").write_text(json.dumps(dict(env_info(), backend=be.name), indent=2))
            plan = probe_plan(be, th["think_token_ids"], th["n_think_tokens"])
            p = None
            for br, ba, kind in plan:
                if (r["id"], br) in done:
                    continue
                p = p or be.think_prompt_ids(r["problem"])
                jobs.append((r["id"], p, th["think_token_ids"], br, ba, kind))
        if not jobs:
            continue
        recs = run_probes(be, jobs)
        append_jsonl(out, recs)
        ntok += sum(x["n_generated"] for x in recs)
        nprobe += len(recs)
        dt = time.time() - t0
        print(f"[probes] questions {c + len(chunk)}/{len(qs)}  probes {nprobe}  {dt:.0f}s")
    print(f"[probes] done: {nprobe} new probes, {ntok} tokens, {time.time() - t0:.0f}s")
    if be is not None:
        append_jsonl(rd / "timings.jsonl", [dict(stage="probes", n=nprobe, tokens=ntok, seconds=round(time.time() - t0, 1), backend=be.name, gpu=env_info()["gpu"])])


if __name__ == "__main__":
    main()
