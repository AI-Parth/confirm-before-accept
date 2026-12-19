"""Stage 3: one greedy thinking trace per question, stored as token ids and text.

Two phases per question:
  1. prompt = chat template (thinking on) + '<think>\\n'; generate up to 4,096 tokens, stop at </think>.
  2. If </think> was produced, continue from it; if the cap was hit, force '\\n</think>\\n\\n'
     (truncated=True). Generate the final answer (<= 512 tokens).

python gen_think.py --model qwen3-1.7b --dataset calib --pilot --limit 10
"""
from __future__ import annotations

import argparse
import json
import time

import config
from backend import Backend, env_info, make_backend
from data import add_common_args, append_jsonl, load_cache, select_rows
from equiv import extract_answer


def run_think(be: Backend, items: list, cap: int = None, min_think: int = 0) -> list[dict]:
    """items: (id, prompt_ids ending in '<think>\n' [+prefill]) or (id, prompt_ids, prev_think_ids).
    With prev_think_ids (a trace truncated at a lower cap), thinking continues from them; under
    greedy decoding this equals generating with the higher cap from scratch."""
    cap = cap or config.THINK["max_think_tokens"]
    items = [(it[0], it[1], list(it[2]) if len(it) > 2 else []) for it in items]
    g1 = be.generate([p + prev for _, p, prev in items], temperature=config.THINK["temperature"],
                     max_tokens=[cap - len(prev) for _, _, prev in items], stop_token_ids=[be.think_end_id],
                     min_tokens=min_think)
    forced_end = be.encode("\n</think>\n\n")
    p2, meta = [], []
    for (qid, p, prev), g in zip(items, g1):
        ids = prev + list(g.token_ids)
        natural = bool(g.token_ids) and ids[-1] == be.think_end_id
        if natural:
            think_ids = ids[:-1]
            p2.append(p + ids)                 # continue after the model's own </think>
        else:
            think_ids = [t for t in ids if t not in be.eos_ids]
            p2.append(p + think_ids + forced_end)
        meta.append((qid, think_ids, natural, g.finish_reason == "length",
                     bool(g.token_ids) and ids[-1] in be.eos_ids, len(prev)))
    g2 = be.generate(p2, temperature=config.THINK["temperature"], max_tokens=config.THINK["max_answer_tokens"])
    recs = []
    for (qid, think_ids, natural, hit_cap, eos_in_think, n_prev), g in zip(meta, g2):
        recs.append(dict(
            id=qid, think_token_ids=think_ids, think_text=be.decode(think_ids),
            answer_text=g.text, answer=extract_answer(g.text),
            n_think_tokens=len(think_ids) + (1 if natural else 0),  # count the generated </think>
            n_answer_tokens=len(g.token_ids),
            truncated=not natural, hit_cap=bool(hit_cap), eos_in_think=bool(eos_in_think),
            answer_truncated=g.finish_reason == "length", think_cap=cap, extended_from=n_prev or None))
    return recs


def main():
    ap = add_common_args(argparse.ArgumentParser())
    ap.add_argument("--extend", action="store_true",
                    help="continue cached traces that were truncated at a lower cap up to config cap")
    args = ap.parse_args()
    cap = config.THINK["max_think_tokens"]
    rows = select_rows(args.dataset, args.limit, args.pilot, args.shard)
    rd = config.run_dir(args.model, args.dataset + args.tag)
    out = rd / "think.jsonl"
    cached = load_cache(out)
    if args.extend:
        todo = [(r, cached[r["id"]]) for r in rows if r["id"] in cached and cached[r["id"]]["truncated"]
                and cached[r["id"]].get("think_cap", 4096) < cap]
    else:
        todo = [(r, None) for r in rows if r["id"] not in cached]
    print(f"[think] {len(rows)} questions, {len(cached)} cached, {len(todo)} to "
          f"{'extend' if args.extend else 'generate'} (cap {cap}) -> {out}")
    if not todo:
        return
    be = make_backend(args.model, args.backend)
    (rd / "env_think.json").write_text(json.dumps(dict(env_info(), backend=be.name), indent=2))
    t0, ntok = time.time(), 0
    for c in range(0, len(todo), args.chunk):
        chunk = todo[c:c + args.chunk]
        items = [(r["id"], be.think_prompt_ids(r["problem"])) + ((old["think_token_ids"],) if old else ())
                 for r, old in chunk]
        recs = run_think(be, items, cap)
        ntok += sum(r["n_think_tokens"] - (r["extended_from"] or 0) + r["n_answer_tokens"] for r in recs)
        append_jsonl(out, recs)   # later lines win in load_cache
        dt = time.time() - t0
        print(f"[think] {c + len(chunk)}/{len(todo)}  {ntok / dt:.0f} tok/s  {dt:.0f}s  "
              f"truncated: {sum(r['truncated'] for r in recs)}/{len(recs)} in chunk")
    dt = time.time() - t0
    print(f"[think] done: {len(todo)} traces, {ntok} tokens, {dt:.0f}s, {ntok / max(dt, 1e-9):.0f} tok/s")
    append_jsonl(rd / "timings.jsonl", [dict(stage="think_extend" if args.extend else "think", n=len(todo), tokens=ntok,
                                             seconds=round(dt, 1), backend=be.name, gpu=env_info()["gpu"])])


if __name__ == "__main__":
    main()
