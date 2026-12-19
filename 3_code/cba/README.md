# Confirm-Before-Accept (CBA)

Inference-only study of DART's failure on small reasoning models (Qwen3-1.7B, Qwen3-0.6B) on MATH-500,
and a fix: accept an agreed NoThink draft only after a short thinking prefix of *b* tokens
independently reaches the same answer.

All generations are produced once into JSONL caches; every method (CBA and all baselines) is then
computed offline by `simulate.py`.

## Layout

| File | Role |
|---|---|
| `config.py` | Every constant (models, decoding, grid, paths) |
| `data.py` | MATH-500, calibration split (300 MATH-test problems not in MATH-500, stratified by level; 150 flagged as pilot), GSM8K; resumable JSONL I/O |
| `equiv.py` | `extract_answer`, `is_equiv`: the single equivalence function for agreement, confirmation and grading |
| `backend.py` | `generate()` over vLLM (raw token-id prompts) or transformers |
| `gen_drafts.py` | Stage 2: 6 NoThink drafts / question with log-probs |
| `gen_think.py` | Stage 3: one greedy thinking trace / question (token ids + text) |
| `gen_probes.py` | Stage 4: trial answer at every checkpoint b |
| `gen_informed.py` | Stage 5: informed-confirmation traces + probes (ablation) |
| `simulate.py` | Stage 6: all policies over the caches (**contribution code: `cba()`**) |
| `analyse.py` | Stage 7: pilot report, b selection, McNemar, bootstrap, figures |
| `merge_runs.py` | Merge shard outputs (Kaggle GPUs / accounts) into `runs/` |
| `kaggle/` | Kaggle kernel runner |
| `DEVIATIONS.md` | Every departure from the plan |

Code derived from DART: none (DART's extractor was reviewed and not reused; see DEVIATIONS.md).

## Environment

Linux or WSL2 (vLLM is Linux-only):

```bash
bash scripts/setup_wsl.sh          # uv venv at ~/cba-env with vllm, transformers, datasets, sympy, ...
source ~/cba-env/bin/activate
python -m pytest tests -q          # equivalence + simulator identity tests
```

## Reproduce

```bash
python data.py                                         # data/math500.jsonl, data/calib.jsonl, data/meta.json

# pilot (150 calibration problems, Qwen3-1.7B)
for s in drafts think probes; do python gen_$s.py --model qwen3-1.7b --dataset calib --pilot; done
python simulate.py --model qwen3-1.7b --dataset calib --pilot
python analyse.py  --model qwen3-1.7b --dataset calib --pilot-report

# full calibration + choose b (never on MATH-500)
for s in drafts think probes; do python gen_$s.py --model qwen3-1.7b --dataset calib; done
python simulate.py --model qwen3-1.7b --dataset calib
python analyse.py  --model qwen3-1.7b --dataset calib --choose-b

# test set
for s in drafts think probes informed; do python gen_$s.py --model qwen3-1.7b --dataset math500; done
python simulate.py --model qwen3-1.7b --dataset math500
python analyse.py  --model qwen3-1.7b --dataset math500 --b <b from calibration>
```

The same commands with `--model qwen3-0.6b` give the 0.6B results. Large runs were sharded over
Kaggle (2x T4 per notebook, `kaggle/`) and merged with `merge_runs.py`.

Report tables, figures and slides (after both models are simulated):

```bash
python analyse.py --model qwen3-1.7b --dataset math500 --b 128      # figures + summary JSON
python analyse.py --model qwen3-0.6b --dataset math500 --b 128
python report_tables.py --b qwen3-1.7b=128 qwen3-0.6b=128 \
    --tau qwen3-1.7b=0.7 qwen3-0.6b=0.95 --bfix qwen3-1.7b=6144 qwen3-0.6b=6144 \
    --bseq qwen3-1.7b=3072 qwen3-0.6b=3072                          # ../report/generated/*.tex
python build_slides.py                                              # ../slides/CBA_slides.pptx
cd ../report && tectonic -X compile main.tex                                  # ../report/main.pdf
```

All settings above (b=128, tau, fixed-budget b) were chosen on the calibration set; `--bseq` is the
post-hoc cost-aware setting, marked † in the report. After results were in, `equiv.py` was fixed for
answer formats it mis-graded (subscript bases, `x \in [...]`, labelled multiple-choice answers, case);
every method was re-simulated with the fixed grader. See `DEVIATIONS.md`.

Every generation stage is resumable (skips cached ids, appends line by line) and shardable
(`--shard k/n`). Outputs: `runs/{model}/{dataset}/{drafts,think,probes,informed}.jsonl`, `results/`.
