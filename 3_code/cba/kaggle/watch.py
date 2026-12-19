"""Poll Kaggle kernels across accounts; exit when any watched kernel reaches a terminal state.

python kaggle/watch.py choudharymanas/cba-17b-main parthasati/cba-06b-calib ...
Credentials per owner: ~/.kaggle/kaggle.json (default account) or ~/.kaggle/teammates/<owner>.json.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home() / ".kaggle"
default_user = json.load(open(HOME / "kaggle.json"))["username"]


def status(slug):
    owner = slug.split("/")[0]
    env = dict(os.environ, PYTHONUTF8="1")
    if owner != default_user:
        c = json.load(open(HOME / "teammates" / f"{owner}.json"))
        env.update(KAGGLE_USERNAME=c["username"], KAGGLE_KEY=c["key"])
    r = subprocess.run(["kaggle", "kernels", "status", slug], env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    out = (r.stdout + r.stderr).strip().splitlines()
    out = [l for l in out if "outdated" not in l]
    return out[-1] if out else "?"


slugs = sys.argv[1:]
last = {}
while True:
    done = []
    for s in slugs:
        st = status(s)
        if st != last.get(s):
            print(time.strftime("%H:%M:%S"), s, st, flush=True)
            last[s] = st
        if any(k in st for k in ("COMPLETE", "ERROR", "CANCEL")):
            done.append(s)
    if done:
        print("FINISHED:", " ".join(done), flush=True)
        break
    time.sleep(120)
