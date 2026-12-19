#!/usr/bin/env bash
pkill -f laptop_batch1.sh; sleep 1; pkill -f "gen_drafts.py" ; sleep 5; pgrep -fa "gen_|vllm" | head -3; echo stopped
