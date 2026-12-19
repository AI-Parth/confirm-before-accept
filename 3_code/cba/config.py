"""Every constant from Section 5 of the project plan. Change values here only, and log changes in DEVIATIONS.md."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNS_DIR = Path(os.environ.get("CBA_RUNS_DIR", ROOT / "runs"))
RESULTS_DIR = Path(os.environ.get("CBA_RESULTS_DIR", ROOT / "results"))
DATA_DIR = Path(os.environ.get("CBA_DATA_DIR", ROOT / "data"))

# ---- Models ----
MODELS = {
    "qwen3-1.7b": "Qwen/Qwen3-1.7B",
    "qwen3-0.6b": "Qwen/Qwen3-0.6B",
}
MAIN_MODEL = "qwen3-1.7b"

# ---- Datasets ----
MATH500_HF = "HuggingFaceH4/MATH-500"
# Full MATH test split (5,000 problems); calibration is drawn from it, excluding MATH-500 ids.
MATH_FULL_CANDIDATES = [
    ("EleutherAI/hendrycks_math", None),  # per-subject configs, concatenated
    ("nlile/hendrycks-MATH-benchmark", None),
]
GSM8K_HF = ("openai/gsm8k", "main")
CALIB_SIZE = 300
PILOT_SIZE = 150
CALIB_SEED = 0

# ---- Prompt ----
PROMPT_SUFFIX = "Put your final answer within \\boxed{}."


def user_prompt(problem: str) -> str:
    return f"{problem}\n{PROMPT_SUFFIX}"


PROBE_SUFFIX = "\n</think>\n\nThe final answer is \\boxed{"
INFORMED_PREFILL = "A quick attempt gave the answer {x}. Let me verify this carefully from scratch.\n"

# ---- Decoding ----
DRAFT = dict(temperature=0.6, top_p=0.95, max_tokens=1024)
DRAFT_SEEDS = [0, 1, 2, 3, 4, 5]
DART_PAIRS = [(0, 1), (2, 3), (4, 5)]
DART_TRIPLES = [(0, 1, 2), (3, 4, 5)]

# max_answer_tokens: plan said 512; raised to 1,536 (see DEVIATIONS.md: Qwen3's post-</think>
# answer re-derives the solution and needed 548-853 tokens in 4/10 test traces).
# max_think_tokens: plan said 4,096; raised to 8,192 after the pilot (38% of traces hit 4,096, 0.7% loop).
THINK = dict(temperature=0.0, max_think_tokens=int(os.environ.get("CBA_THINK_CAP", 8192)), max_answer_tokens=1536)
PROBE = dict(temperature=0.0, max_tokens=32)
LOGPROBS = 1  # store logprob of the sampled token only

# ---- Checkpoint grid ----
GRID = [128, 256, 384, 512, 768, 1024, 1536, 2048, 3072, 4096, 6144]  # 4096, 6144 added with the 8,192 cap

# ---- Baseline settings ----
DEER_THRESHOLD = 0.95
DYNASOR_WINDOW = 3
BOOTSTRAP_RESAMPLES = 1000
GLOBAL_SEED = 0


def run_dir(model_key: str, dataset: str) -> Path:
    d = RUNS_DIR / model_key / dataset
    d.mkdir(parents=True, exist_ok=True)
    return d
