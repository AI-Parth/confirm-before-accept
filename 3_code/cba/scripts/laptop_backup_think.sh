#!/usr/bin/env bash
# Backup for Kaggle job cba-17b-main: 1.7B greedy think (cap 8192) on MATH-500, then probes, on the laptop GPU.
# Writes to runs_laptop/ (separate from runs/) and is used only if the Kaggle job fails.
export CBA_GPU_UTIL=${CBA_GPU_UTIL:-0.72} CBA_RUNS_DIR="$PWD/runs_laptop"
f() { grep --line-buffered -E "^\[|Error|Traceback"; }
python gen_think.py --model qwen3-1.7b --dataset math500 --chunk 64 2>&1 | f
python gen_probes.py --model qwen3-1.7b --dataset math500 --chunk 128 2>&1 | f
