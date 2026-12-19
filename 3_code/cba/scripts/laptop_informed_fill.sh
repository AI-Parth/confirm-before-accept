#!/usr/bin/env bash
export CBA_GPU_UTIL=0.72
f() { grep --line-buffered -E "^\[|Error|Traceback"; }
python gen_informed.py --model qwen3-1.7b --dataset math500 2>&1 | f
python gen_informed.py --model qwen3-1.7b --dataset math500 --min-think 256 2>&1 | f
