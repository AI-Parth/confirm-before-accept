"""Kaggle kernel entry point (pushed by kaggle/push_job.py, which fills in JOB).

Runs one job on both T4s, one shard per GPU, each writing to its own runs dir.
vLLM is installed into a separate venv so that Kaggle's own torch/transformers stay intact
for the transformers fallback. Outputs: /kaggle/working/runs_gpu{k}/..., log_gpu{k}.txt.
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time

JOB = {}  # filled in by push_job.py
W = "/kaggle/working"
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


def sh(cmd, **kw):
    log("$", cmd)
    return subprocess.run(cmd, shell=True, **kw)


# ---------------------------------------------------------------- code
CODE = os.path.join(W, "cba")
src = None
for p in glob.glob("/kaggle/input/**/config.py", recursive=True):
    if os.path.exists(os.path.join(os.path.dirname(p), "gen_think.py")):
        src = os.path.dirname(p)
        break
if src:
    shutil.copytree(src, CODE, dirs_exist_ok=True)
else:
    tars = glob.glob("/kaggle/input/**/cba_code.tar*", recursive=True)
    assert tars, "code dataset not attached"
    os.makedirs(CODE, exist_ok=True)
    with tarfile.open(tars[0]) as tf:
        tf.extractall(CODE)
log("job:", json.dumps(JOB))
sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv")

# ---------------------------------------------------------------- backend
backend, py = "hf", sys.executable
CHECK = ("-c \"import torch, vllm; assert torch.cuda.is_available(); "
         "print('vllm', vllm.__version__, 'torch', torch.__version__, torch.version.cuda)\"")
if JOB.get("backend", "vllm") == "vllm":
    # Kaggle's image may already ship vLLM; use it if it imports and sees the GPU.
    if sh(f"{sys.executable} {CHECK}").returncode == 0:
        backend = "vllm"
    else:  # separate venv so the stock torch stays intact for the transformers fallback
        venv = "/kaggle/tmp/vllm-env"
        r = sh(f"pip install -q uv && uv venv {venv} --python 3.12 && "
               f"uv pip install --python {venv}/bin/python vllm sympy 2>&1 | tail -15", timeout=1500)
        if sh(f"{venv}/bin/python {CHECK}").returncode == 0:
            backend, py = "vllm", f"{venv}/bin/python"
log("backend:", backend, py)

# ---------------------------------------------------------------- shards
ngpu = JOB.get("gpus", 2)
# cache datasets: a runs/ directory (auto-extracted) or runs.tar
for t in glob.glob("/kaggle/input/**/runs.tar", recursive=True):
    with tarfile.open(t) as tf:
        tf.extractall(os.path.join(W, "_cache_in"))
procs = []
for k in range(ngpu):
    runs = os.path.join(W, f"runs_gpu{k}")
    for cache in glob.glob("/kaggle/input/**/runs", recursive=True) + glob.glob(f"{W}/_cache_in/runs"):
        if os.path.isdir(cache):
            shutil.copytree(cache, runs, dirs_exist_ok=True)
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(k), CBA_RUNS_DIR=runs, CBA_BACKEND=backend,
               CBA_GPU_UTIL=str(JOB.get("gpu_util", 0.90)), VLLM_USE_FLASHINFER_SAMPLER="0",
               TOKENIZERS_PARALLELISM="false")
    env.update(JOB.get("env", {}))
    cmds = []
    # steps: [[stage, dataset, extra-args-string], ...]; legacy form: stages + dataset + extra
    steps = JOB.get("steps") or [[st, JOB["dataset"], " ".join(JOB.get("extra", []))] for st in JOB["stages"]]
    for st, ds, extra in steps:
        cmds.append(f"{py} gen_{st}.py --model {JOB['model']} --dataset {ds} "
                    f"--shard {k}/{ngpu} --backend {backend} {extra}")
    script = " ; ".join(cmds)   # a failed step does not block the following ones
    lf = open(os.path.join(W, f"log_gpu{k}.txt"), "w")
    procs.append(subprocess.Popen(script, shell=True, cwd=CODE, env=env, stdout=lf, stderr=subprocess.STDOUT))
    log(f"GPU{k}:", script)

while any(p.poll() is None for p in procs):
    time.sleep(120)
    for k in range(ngpu):
        try:
            lines = [l for l in open(os.path.join(W, f"log_gpu{k}.txt"), errors="ignore").read().splitlines()
                     if l.startswith("[") and "]" in l[:12]]
            log(f"GPU{k}:", lines[-1] if lines else "(starting)")
        except Exception:  # noqa: BLE001
            pass
for k, p in enumerate(procs):
    log(f"GPU{k} exit {p.returncode}")
    if p.returncode:
        sh(f"tail -40 {W}/log_gpu{k}.txt")
shutil.rmtree(CODE, ignore_errors=True)   # keep the output small: runs_gpu*/ and logs only
# drop the copied input caches that this job did not change (keeps the output listing short)
for k in range(ngpu):
    for f in glob.glob(os.path.join(W, f"runs_gpu{k}", "**", "*.jsonl"), recursive=True):
        if os.path.getmtime(f) < T0 + 60:
            os.remove(f)
shutil.rmtree(os.path.join(W, "_cache_in"), ignore_errors=True)
