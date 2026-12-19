"""Diagnostic (not part of the pipeline): how long does the post-</think> answer need to be?
Re-generates the answer phase with a 2,048-token cap for traces whose 512-token answer had no \\boxed{}.
"""
import json
import sys

sys.path.insert(0, ".")
import config  # noqa: E402
from backend import make_backend  # noqa: E402
from data import load_cache, load_dataset_rows  # noqa: E402
from equiv import extract_answer, is_equiv, last_boxed  # noqa: E402


def main():
    model, dataset = "qwen3-1.7b", "calib"
    rd = config.RUNS_DIR / model / dataset
    think = load_cache(rd / "think.jsonl")
    gold = {r["id"]: r for r in load_dataset_rows(dataset)}
    bad = [t for t in think.values() if t["answer"] is None]
    print(f"{len(bad)}/{len(think)} answers without \\boxed at cap 512")
    be = make_backend(model)
    prompts = []
    for t in bad:
        p = be.think_prompt_ids(gold[t["id"]]["problem"]) + t["think_token_ids"]
        p += [be.think_end_id] if not t["truncated"] else be.encode("\n</think>\n\n")
        prompts.append(p)
    gens = be.generate(prompts, temperature=0.0, max_tokens=2048)
    for t, g in zip(bad, gens):
        a = extract_answer(g.text)
        in_think = last_boxed(t["think_text"])
        print(json.dumps(dict(id=t["id"], truncated_think=t["truncated"], answer_tokens_needed=len(g.token_ids),
                              finished=g.finish_reason, answer=a, correct=is_equiv(a, gold[t["id"]]["answer"]),
                              boxed_in_thinking=in_think,
                              thinking_box_correct=is_equiv(in_think, gold[t["id"]]["answer"]))))


if __name__ == "__main__":
    main()
