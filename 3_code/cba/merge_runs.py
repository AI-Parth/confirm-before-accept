"""Merge shard outputs (e.g. Kaggle runs_gpu0/, runs_gpu1/, or teammates' runs) into runs/.

python merge_runs.py downloads/runs_gpu0 downloads/runs_gpu1
Rows are deduplicated by their cache key; existing rows in runs/ are kept.
"""
import json
import sys
from pathlib import Path

import config

KEYS = {
    "drafts.jsonl": lambda r: (r["id"], r["seed"]),
    "think.jsonl": lambda r: r["id"],
    "probes.jsonl": lambda r: (r["id"], r["b_requested"]),
    "informed.jsonl": lambda r: r["id"],
    "informed_min256.jsonl": lambda r: r["id"],
    "timings.jsonl": lambda r: json.dumps(r, sort_keys=True),
}


def merge(srcs):
    for src in map(Path, srcs):
        for f in src.rglob("*.jsonl"):
            if f.name not in KEYS:
                continue
            rel = f.relative_to(src)
            dst = config.RUNS_DIR / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            key = KEYS[f.name]
            cap = lambda r: r.get("think_cap", 4096)  # traces extended to a higher cap replace older ones
            seen = {}
            if dst.exists():
                for line in open(dst, encoding="utf-8"):
                    try:
                        r = json.loads(line)
                        seen[key(r)] = cap(r)
                    except json.JSONDecodeError:
                        pass
            added = 0
            with open(dst, "a", encoding="utf-8") as out:
                for line in open(f, encoding="utf-8"):
                    try:
                        r = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    k = key(r)
                    if k in seen and cap(r) <= seen[k]:
                        continue
                    seen[k] = cap(r)
                    out.write(json.dumps(r, ensure_ascii=False) + "\n")   # later lines win on load
                    added += 1
            print(f"{rel}: +{added}")
        for f in src.rglob("env_*.json"):
            dst = config.RUNS_DIR / f.relative_to(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                dst.write_text(f.read_text())


if __name__ == "__main__":
    merge(sys.argv[1:])
