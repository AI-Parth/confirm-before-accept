"""Stage 2: six NoThink drafts per question (seeds 0-5) with token log-probabilities.

python gen_drafts.py --model qwen3-1.7b --dataset calib --pilot --limit 10
"""
from __future__ import annotations

import argparse
import json
import time

import config
from backend import env_info, make_backend
from data import add_common_args, append_jsonl, done_keys, select_rows
from equiv import _BOX_RE, _match_brace, extract_answer


def answer_span_logprobs(token_strs: list[str], logprobs: list[float]) -> list[float]:
    """Log-probs of the tokens overlapping the content of the last \\boxed{...}."""
    if not token_strs:
        return []
    text = "".join(token_strs)
    span = None
    for m in _BOX_RE.finditer(text):
        end = _match_brace(text, m.end())
        if end is not None:
            span = (m.end(), end)
    if span is None:
        return []
    out, pos = [], 0
    for s, lp in zip(token_strs, logprobs):
        a, b = pos, pos + len(s)
        if b > span[0] and a < span[1]:
            out.append(lp)
        pos = b
    return out


def main():
    ap = add_common_args(argparse.ArgumentParser())
    args = ap.parse_args()
    rows = select_rows(args.dataset, args.limit, args.pilot, args.shard)
    rd = config.run_dir(args.model, args.dataset + args.tag)
    out = rd / "drafts.jsonl"
    done = done_keys(out, lambda r: (r["id"], r["seed"]))
    todo = [(r, s) for r in rows for s in config.DRAFT_SEEDS if (r["id"], s) not in done]
    print(f"[drafts] {len(rows)} questions, {len(done)} drafts cached, {len(todo)} to generate -> {out}")
    if not todo:
        return
    be = make_backend(args.model, args.backend)
    (rd / "env_drafts.json").write_text(json.dumps(dict(env_info(), backend=be.name), indent=2))
    prompt_cache = {}
    t0, ntok = time.time(), 0
    step = args.chunk * len(config.DRAFT_SEEDS)
    for c in range(0, len(todo), step):
        chunk = todo[c:c + step]
        prompts = []
        for r, s in chunk:
            if r["id"] not in prompt_cache:
                prompt_cache[r["id"]] = be.chat_ids(r["problem"], thinking=False)
            prompts.append(prompt_cache[r["id"]])
        gens = be.generate(prompts, temperature=config.DRAFT["temperature"], top_p=config.DRAFT["top_p"],
                           max_tokens=config.DRAFT["max_tokens"], seeds=[s for _, s in chunk], logprobs=True)
        recs = []
        for (r, s), g in zip(chunk, gens):
            ntok += len(g.token_ids)
            recs.append(dict(
                id=r["id"], seed=s, text=g.text, answer=extract_answer(g.text),
                n_tokens=len(g.token_ids), token_logprobs=[round(x, 5) for x in g.logprobs],
                answer_span_logprobs=[round(x, 5) for x in answer_span_logprobs(g.token_strs, g.logprobs)],
                truncated=g.finish_reason == "length"))
        append_jsonl(out, recs)
        dt = time.time() - t0
        print(f"[drafts] {c + len(chunk)}/{len(todo)}  {ntok / dt:.0f} tok/s  {dt:.0f}s")
    dt = time.time() - t0
    print(f"[drafts] done: {len(todo)} drafts, {ntok} tokens, {dt:.0f}s, {ntok / max(dt, 1e-9):.0f} tok/s")
    append_jsonl(rd / "timings.jsonl", [dict(stage="drafts", n=len(todo), tokens=ntok, seconds=round(dt, 1), backend=be.name, gpu=env_info()["gpu"])])


if __name__ == "__main__":
    main()
