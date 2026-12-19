#!/usr/bin/env bash
pkill -f laptop_backup_think.sh; pkill -f gen_think.py; pkill -f gen_probes.py; sleep 5; pgrep -fa "gen_|vllm" | head -3; echo stopped
