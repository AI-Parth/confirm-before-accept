#!/usr/bin/env bash
# Laptop share after the pilot: 1.7B drafts (calib rest + MATH-500), then the 0.6B pilot at the 8,192 cap.
export CBA_GPU_UTIL=${CBA_GPU_UTIL:-0.72}
f() { grep --line-buffered -E "^\[|Error|Traceback"; }
python gen_drafts.py --model qwen3-1.7b --dataset calib --chunk 128 2>&1 | f
python gen_drafts.py --model qwen3-1.7b --dataset math500 --chunk 128 2>&1 | f
for s in drafts think probes; do python gen_$s.py --model qwen3-0.6b --dataset calib --pilot --chunk 64 2>&1 | f; done
python simulate.py --model qwen3-0.6b --dataset calib --pilot
python analyse.py --model qwen3-0.6b --dataset calib --pilot-report
