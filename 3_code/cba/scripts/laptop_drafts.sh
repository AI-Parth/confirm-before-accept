#!/usr/bin/env bash
# Laptop share: NoThink drafts for both models and both datasets (thinking runs on Kaggle T4s).
export CBA_GPU_UTIL=${CBA_GPU_UTIL:-0.72} CBA_MAX_LEN=2048
f() { grep --line-buffered -E "^\[|Error|Traceback"; }
for m in qwen3-1.7b qwen3-0.6b; do
  for d in calib math500; do python gen_drafts.py --model $m --dataset $d --chunk 128 2>&1 | f; done
done
