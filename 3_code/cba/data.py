"""Stage 1 data: MATH-500 (test), calibration split (300 MATH test problems not in MATH-500,
stratified by level; first-half-per-level flagged as the 150-problem pilot), optional GSM8K.

Usage:  python data.py            # writes data/math500.jsonl, data/calib.jsonl, data/meta.json
        python data.py --gsm8k    # also writes data/gsm8k.jsonl
"""
from __future__ import annotations

import argparse
import json
import random
import re
from collections import defaultdict

import config
from equiv import last_boxed

SUBJECTS = ["algebra", "counting_and_probability", "geometry", "intermediate_algebra",
            "number_theory", "prealgebra", "precalculus"]


def _norm_text(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def append_jsonl(path, rows):
    """Append rows and flush, so an interrupted stage loses at most the current chunk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        f.flush()


def done_keys(path, key_fn):
    """Keys already present in a cache file (tolerates a torn last line)."""
    keys = set()
    if not path.exists():
        return keys
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                keys.add(key_fn(json.loads(line)))
            except json.JSONDecodeError:
                pass
    return keys


def load_cache(path, key_fn=lambda r: r["id"]):
    """Read a cache file into {key: row}; later lines win; torn lines skipped."""
    out = {}
    if not path.exists():
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            out[key_fn(r)] = r
    return out


def select_rows(dataset: str, limit: int = None, pilot: bool = False, shard: str = None):
    """dataset in {calib, math500, gsm8k}. shard='k/n' keeps every n-th row starting at k."""
    rows = load_dataset_rows(dataset)
    if pilot:
        rows = [r for r in rows if r.get("pilot")]
    if limit:
        rows = rows[:limit]
    if shard:
        k, n = map(int, shard.split("/"))
        rows = rows[k::n]
    return rows


def add_common_args(ap):
    ap.add_argument("--model", default=config.MAIN_MODEL, choices=list(config.MODELS))
    ap.add_argument("--dataset", default="calib", choices=["calib", "math500", "gsm8k"])
    ap.add_argument("--limit", type=int, default=None, help="first N rows only (after --pilot)")
    ap.add_argument("--pilot", action="store_true", help="only the 150 pilot rows of calib")
    ap.add_argument("--shard", default=None, help="k/n: process every n-th question from k")
    ap.add_argument("--backend", default=None, choices=["vllm", "hf"])
    ap.add_argument("--chunk", type=int, default=64, help="questions per append chunk")
    ap.add_argument("--tag", default="", help="suffix for the run dir, e.g. '_pilot'")
    return ap


def load_dataset_rows(name: str) -> list[dict]:
    """Return rows with keys id, problem, answer, level (int or None), subject."""
    p = config.DATA_DIR / f"{name}.jsonl"
    if not p.exists():
        raise FileNotFoundError(f"{p} missing; run `python data.py` first")
    return read_jsonl(p)


def load_math500():
    from datasets import load_dataset
    ds = load_dataset(config.MATH500_HF, split="test")
    rows = []
    for r in ds:
        rows.append(dict(id=r["unique_id"], problem=r["problem"], answer=r["answer"],
                         level=int(r["level"]), subject=r["subject"]))
    return rows


def load_math_full():
    """Full MATH test split. Tries mirrors in order; returns (rows, mirror_name)."""
    from datasets import load_dataset
    errors = []
    # Mirror 1: EleutherAI/hendrycks_math, one config per subject
    try:
        rows = []
        for subj in SUBJECTS:
            ds = load_dataset("EleutherAI/hendrycks_math", subj, split="test")
            for i, r in enumerate(ds):
                lvl = re.search(r"\d", r["level"])
                rows.append(dict(id=f"mathtest/{subj}/{i}", problem=r["problem"],
                                 answer=last_boxed(r["solution"]),
                                 level=int(lvl.group()) if lvl else None, subject=subj))
        return rows, "EleutherAI/hendrycks_math"
    except Exception as e:  # noqa: BLE001
        errors.append(f"EleutherAI/hendrycks_math: {e!r}")
    # Mirror 2
    try:
        ds = load_dataset("nlile/hendrycks-MATH-benchmark", split="test")
        rows = []
        for i, r in enumerate(ds):
            lvl = re.search(r"\d", str(r.get("level", "")))
            rows.append(dict(id=r.get("unique_id", f"mathtest/{i}"), problem=r["problem"],
                             answer=r.get("answer") or last_boxed(r["solution"]),
                             level=int(lvl.group()) if lvl else None,
                             subject=r.get("subject", r.get("type", ""))))
        return rows, "nlile/hendrycks-MATH-benchmark"
    except Exception as e:  # noqa: BLE001
        errors.append(f"nlile/hendrycks-MATH-benchmark: {e!r}")
    raise RuntimeError("No MATH full-test mirror loaded:\n" + "\n".join(errors))


def build_calibration(full_rows, math500_rows, n=config.CALIB_SIZE, seed=config.CALIB_SEED):
    excl = {_norm_text(r["problem"]) for r in math500_rows}
    pool = [r for r in full_rows
            if _norm_text(r["problem"]) not in excl and r["answer"] and r["level"] in {1, 2, 3, 4, 5}]
    by_level = defaultdict(list)
    for r in pool:
        by_level[r["level"]].append(r)
    # proportional allocation (largest remainder)
    total = len(pool)
    quotas = {lv: n * len(v) / total for lv, v in by_level.items()}
    alloc = {lv: int(q) for lv, q in quotas.items()}
    for lv in sorted(quotas, key=lambda k: quotas[k] - alloc[k], reverse=True)[: n - sum(alloc.values())]:
        alloc[lv] += 1
    rng = random.Random(seed)
    calib = []
    for lv in sorted(by_level):
        rows = sorted(by_level[lv], key=lambda r: r["id"])
        pick = rng.sample(rows, alloc[lv])
        half = (alloc[lv] + 1) // 2 if lv % 2 else alloc[lv] // 2  # alternate rounding -> 150 total
        for i, r in enumerate(pick):
            calib.append(dict(r, pilot=i < half))
    # fix pilot count to exactly PILOT_SIZE
    n_pilot = sum(r["pilot"] for r in calib)
    if n_pilot != config.PILOT_SIZE:
        flip_to = n_pilot < config.PILOT_SIZE
        for r in calib:
            if n_pilot == config.PILOT_SIZE:
                break
            if r["pilot"] != flip_to:
                r["pilot"] = flip_to
                n_pilot += 1 if flip_to else -1
    return calib, len(pool), alloc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gsm8k", action="store_true")
    args = ap.parse_args()

    m500 = load_math500()
    write_jsonl(config.DATA_DIR / "math500.jsonl", m500)
    full, mirror = load_math_full()
    calib, pool_n, alloc = build_calibration(full, m500)
    write_jsonl(config.DATA_DIR / "calib.jsonl", calib)
    meta = dict(math500_source=config.MATH500_HF, math500_n=len(m500),
                math_full_mirror=mirror, math_full_n=len(full), calib_pool_n=pool_n,
                calib_n=len(calib), calib_level_alloc=alloc,
                pilot_n=sum(r["pilot"] for r in calib), calib_seed=config.CALIB_SEED)
    if args.gsm8k:
        from datasets import load_dataset
        ds = load_dataset(*config.GSM8K_HF, split="test")
        g = [dict(id=f"gsm8k/{i}", problem=r["question"],
                  answer=r["answer"].split("####")[-1].strip().replace(",", ""),
                  level=None, subject="gsm8k") for i, r in enumerate(ds)]
        write_jsonl(config.DATA_DIR / "gsm8k.jsonl", g)
        meta["gsm8k_n"] = len(g)
    with open(config.DATA_DIR / "meta.json", "w") as f:
        json.dump(meta, f, indent=2)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
