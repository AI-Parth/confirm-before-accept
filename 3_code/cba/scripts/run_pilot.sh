#!/usr/bin/env bash
# Plan §8 pilot: 150 calibration problems, Qwen3-1.7B, all stages, then simulate + report.
set -e
export CBA_GPU_UTIL=${CBA_GPU_UTIL:-0.72}
M=${1:-qwen3-1.7b}
for s in drafts think probes; do
  python gen_$s.py --model $M --dataset calib --pilot 2>&1 | grep -E "^\[$s\]|Error|Traceback"
done
python simulate.py --model $M --dataset calib --pilot
python analyse.py --model $M --dataset calib --pilot-report
