"""Upload code and launch a Kaggle GPU job; fetch results later.

python kaggle/push_job.py code                                   # create/version private dataset <user>/cba-code
python kaggle/push_job.py run --name cba-smoke --model qwen3-1.7b --dataset math500 \
        --stages drafts think probes --extra "--limit 16"
python kaggle/push_job.py status --name cba-smoke
python kaggle/push_job.py fetch  --name cba-smoke                # download + merge into runs/
Credentials: ~/.kaggle/kaggle.json, or --creds path/to/teammate_kaggle.json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent
STAGE = ROOT / "kaggle" / "_build"
CODE_FILES = ["config.py", "data.py", "equiv.py", "backend.py", "gen_drafts.py", "gen_think.py",
              "gen_probes.py", "gen_informed.py", "simulate.py"]
DATA_FILES = ["data/math500.jsonl", "data/calib.jsonl", "data/meta.json", "data/gsm8k.jsonl"]


def kenv(creds):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    if creds:
        c = json.load(open(creds))
        env.update(KAGGLE_USERNAME=c["username"], KAGGLE_KEY=c["key"])
    return env


def user(creds):
    if creds:
        return json.load(open(creds))["username"]
    return json.load(open(Path.home() / ".kaggle" / "kaggle.json"))["username"]


def kaggle(args, creds, check=True):
    print("$ kaggle", " ".join(args), flush=True)
    r = subprocess.run(["kaggle", *args], env=kenv(creds), capture_output=True, text=True, encoding="utf-8", errors="replace")
    print((r.stdout or "")[-3000:], (r.stderr or "")[-3000:], flush=True)
    if check and r.returncode:
        sys.exit(r.returncode)
    return r


def push_code(creds):
    d = STAGE / "code"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    with tarfile.open(d / "cba_code.tar", "w") as tf:
        for f in CODE_FILES + DATA_FILES:
            if (ROOT / f).exists():
                tf.add(ROOT / f, arcname=f)
    u = user(creds)
    meta = dict(title="cba-code", id=f"{u}/cba-code", licenses=[dict(name="CC0-1.0")])
    (d / "dataset-metadata.json").write_text(json.dumps(meta))
    r = kaggle(["datasets", "status", f"{u}/cba-code"], creds, check=False)
    if r.returncode == 0 and "ready" in r.stdout.lower():
        kaggle(["datasets", "version", "-p", str(d), "-m", "update"], creds)
    else:
        kaggle(["datasets", "create", "-p", str(d)], creds)   # private by default


def push_caches(a):
    """Upload runs/ (all caches) as a private dataset <user>/<name> to resume from on Kaggle."""
    import config
    u = user(a.creds)
    d = STAGE / a.name
    shutil.rmtree(d, ignore_errors=True)
    (d / "runs").mkdir(parents=True)
    shutil.copytree(config.RUNS_DIR, d / "runs", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("*.bak", "pilot_log.txt"))
    with tarfile.open(d / "runs.tar", "w") as tf:
        tf.add(d / "runs", arcname="runs")
    shutil.rmtree(d / "runs")
    meta = dict(title=a.name, id=f"{u}/{a.name}", licenses=[dict(name="CC0-1.0")])
    (d / "dataset-metadata.json").write_text(json.dumps(meta))
    r = kaggle(["datasets", "status", f"{u}/{a.name}"], a.creds, check=False)
    if r.returncode == 0 and "ready" in (r.stdout or "").lower():
        kaggle(["datasets", "version", "-p", str(d), "-m", "update"], a.creds)
    else:
        kaggle(["datasets", "create", "-p", str(d)], a.creds)


def push_run(a):
    u = user(a.creds)
    d = STAGE / a.name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    job = dict(model=a.model, dataset=a.dataset, stages=a.stages, extra=a.extra.split() if a.extra else [],
               gpus=a.gpus, backend=a.backend, gpu_util=a.gpu_util,
               steps=[st.split(":", 2) + [""] * (3 - len(st.split(":", 2))) for st in a.step] or None)
    src = (ROOT / "kaggle" / "run_kaggle.py").read_text()
    src = src.replace("JOB = {}  # filled in by push_job.py", f"JOB = {json.dumps(job)}")
    (d / "run_kaggle.py").write_text(src)
    meta = dict(id=f"{u}/{a.name}", title=a.name, code_file="run_kaggle.py", language="python",
                kernel_type="script", is_private=True, enable_gpu=True, enable_internet=True,
                enable_tpu=False, machine_shape="NvidiaTeslaT4",
                dataset_sources=[f"{u}/cba-code"] + [f"{u}/{c}" for c in a.caches],
                competition_sources=[], kernel_sources=[])
    (d / "kernel-metadata.json").write_text(json.dumps(meta, indent=1))
    kaggle(["kernels", "push", "-p", str(d)], a.creds)


def status(a):
    kaggle(["kernels", "status", f"{user(a.creds)}/{a.name}"], a.creds, check=False)


def fetch(a):
    out = ROOT / "kaggle" / "outputs" / a.name
    out.mkdir(parents=True, exist_ok=True)
    # Fetch result files by name: a bare `kernels output` can stop partway through long file lists.
    slug = f"{user(a.creds)}/{a.name}"
    for pat in ["think\\.jsonl", "probes\\.jsonl", "informed.*\\.jsonl", "drafts\\.jsonl", "timings\\.jsonl",
                "env_.*\\.json", "log_gpu.*\\.txt"]:
        kaggle(["kernels", "output", slug, "-p", str(out), "--force", "--file-pattern", pat], a.creds, check=False)
    shards = sorted(str(p) for p in out.glob("runs_gpu*"))
    if shards and not a.no_merge:
        subprocess.run([sys.executable, str(ROOT / "merge_runs.py"), *shards], cwd=ROOT, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["code", "caches", "run", "status", "fetch"])
    ap.add_argument("--name", default="cba-run")
    ap.add_argument("--model", default="qwen3-1.7b")
    ap.add_argument("--dataset", default="calib")
    ap.add_argument("--stages", nargs="+", default=["drafts", "think", "probes"])
    ap.add_argument("--extra", default="")
    ap.add_argument("--step", action="append", default=[],
                    help="stage:dataset:extra args, repeatable, e.g. think:calib:--extend --pilot")
    ap.add_argument("--gpus", type=int, default=2)
    ap.add_argument("--backend", default="vllm")
    ap.add_argument("--gpu-util", type=float, default=0.90)
    ap.add_argument("--caches", nargs="*", default=[], help="extra dataset slugs with runs/ to resume from")
    ap.add_argument("--creds", default=None)
    ap.add_argument("--no-merge", action="store_true")
    a = ap.parse_args()
    {"code": lambda: push_code(a.creds), "caches": lambda: push_caches(a), "run": lambda: push_run(a), "status": lambda: status(a),
     "fetch": lambda: fetch(a)}[a.cmd]()


if __name__ == "__main__":
    main()
