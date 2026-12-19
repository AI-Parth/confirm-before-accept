"""Stage 5 (ablation): informed confirmation. For questions where draft seeds (0,1) agree, the
thinking block is prefilled with the agreed answer:
    '<think>\\nA quick attempt gave the answer X. Let me verify this carefully from scratch.\\n'
then thinking continues greedily (same caps as gen_think), and probes are run on that trace.
Checkpoint b counts generated thinking tokens after the prefill.

Run only after the pilot go decision (plan §12).
python gen_informed.py --model qwen3-1.7b --dataset calib --pilot --limit 10
"""
from __future__ import annotations

import argparse
import json
import time

import config
from backend import env_info, make_backend
from data import add_common_args, append_jsonl, done_keys, load_cache, select_rows
from equiv import is_equiv
from gen_probes import probe_plan, run_probes
from gen_think import run_think


def main():
    ap = add_common_args(argparse.ArgumentParser())
    ap.add_argument("--min-think", type=int, default=0,
                    help="forbid </think> for the first N generated thinking tokens (variant; output informed_min{N}.jsonl)")
    args = ap.parse_args()
    rows = select_rows(args.dataset, args.limit, args.pilot, args.shard)
    rd = config.run_dir(args.model, args.dataset + args.tag)
    drafts = load_cache(rd / "drafts.jsonl", lambda r: (r["id"], r["seed"]))
    out = rd / ("informed.jsonl" if not args.min_think else f"informed_min{args.min_think}.jsonl")
    done = done_keys(out, lambda r: r["id"])
    todo = []
    for r in rows:
        d0, d1 = drafts.get((r["id"], 0)), drafts.get((r["id"], 1))
        if d0 is None or d1 is None:
            continue
        if is_equiv(d0["answer"], d1["answer"]) and r["id"] not in done:
            todo.append((r, d0["answer"]))
    print(f"[informed] {len(todo)} agreeing questions to generate -> {out}")
    if not todo:
        return
    be = make_backend(args.model, args.backend)
    (rd / "env_informed.json").write_text(json.dumps(dict(env_info(), backend=be.name), indent=2))
    t0, ntok = time.time(), 0
    for c in range(0, len(todo), args.chunk):
        chunk = todo[c:c + args.chunk]
        prompts = {r["id"]: be.think_prompt_ids(r["problem"], prefill=config.INFORMED_PREFILL.format(x=a))
                   for r, a in chunk}
        recs = run_think(be, [(r["id"], prompts[r["id"]]) for r, _ in chunk], min_think=args.min_think)
        jobs = []
        for rec in recs:
            for br, ba, kind in probe_plan(be, rec["think_token_ids"], rec["n_think_tokens"]):
                jobs.append((rec["id"], prompts[rec["id"]], rec["think_token_ids"], br, ba, kind))
        probes = run_probes(be, jobs) if jobs else []
        by_id = {}
        for p in probes:
            by_id.setdefault(p["id"], []).append(p)
        shown = {r["id"]: a for r, a in chunk}
        for rec in recs:
            rec["draft_answer_shown"] = shown[rec["id"]]
            rec["min_think"] = args.min_think
            rec["probes"] = by_id.get(rec["id"], [])
            ntok += rec["n_think_tokens"] + rec["n_answer_tokens"] + sum(p["n_generated"] for p in rec["probes"])
        append_jsonl(out, recs)
        dt = time.time() - t0
        print(f"[informed] {c + len(chunk)}/{len(todo)}  {ntok / dt:.0f} tok/s  {dt:.0f}s")
    dt = time.time() - t0
    append_jsonl(rd / "timings.jsonl", [dict(stage="informed", n=len(todo), tokens=ntok, seconds=round(dt, 1),
                                             backend=be.name, gpu=env_info()["gpu"])])


if __name__ == "__main__":
    main()
