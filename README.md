# Confirm Before You Accept (CBA)

**Fixing Draft-Agreement Routing for Small Reasoning Models**

*AI60213 Course Project (Group G24) — IIT Kharagpur*
*Authors: Parth Asati (24AI10042), Manas Choudhary (24AI10036), Devesh Marya (24AI10024)*

---

## Overview

Hybrid reasoning models such as **Qwen3** expose a switch between a fast **NoThink** mode and a slower, more accurate **Think** mode. Draft-Agreement Routing for Thinking (**DART**) saves compute by sampling two cheap NoThink drafts and accepting their answer whenever they agree, escalating to Think mode only on disagreement. On small reasoning models (0.6B–1.7B), however, same-mode NoThink drafts share systematic errors and frequently agree on wrong answers that thinking would have fixed (*false accepts*).

**Confirm-Before-Accept (CBA)** is a training-free, one-parameter fix:

1. Sample $K = 2$ NoThink drafts and extract their answers $(a_1, a_2)$.
2. If $a_1 \not\equiv a_2$, escalate directly to full thinking.
3. If $a_1 \equiv a_2$ (agreed draft $a_D$), run a **blind** thinking prefix of $b$ tokens (without showing the draft to the thinking prefix) and probe for a trial answer $\hat{a}_b$.
4. Accept $a_D$ if $\hat{a}_b \equiv a_D$; otherwise continue thinking to completion.

CBA interpolates exactly between **DART** ($b = 0$) and **Always-Think** ($b = L$).

<p align="center">
  <img src="3_code/cba/results/fig_architecture.png" alt="Confirm-Before-Accept Architecture" width="85%">
</p>

---

## Key Findings

Evaluated on **MATH-500** across **Qwen3-1.7B** and **Qwen3-0.6B** using a shared cache of offline generations (`simulate.py`), with all hyperparameters ($b$, confidence threshold $\tau$, fixed budget) selected on a disjoint 300-problem calibration split (`calib.jsonl`):

### Qwen3-1.7B on MATH-500

| Method | Accuracy (%) | Mean Tokens | Think-Token Reduction |
|---|---:|---:|---:|
| Always-Think (AT) | 87.8 | 4,774 | 0% |
| NoThink | 65.7 ± 0.6 | 587 | 100% |
| NoThink majority ($K=5$) | 74.0 | 2,951 | 100% |
| DART ($K=2$) | 86.0 ± 0.9 | 3,982 | 41% |
| DART ($K=3$ unanimity) | 87.0 ± 0.6 | 4,811 | 36% |
| Confidence gate ($\tau=0.7$) | 86.0 ± 0.9 | 4,011 | 40% |
| Fixed budget ($b=6144$) | 85.6 | 4,061 | 11% |
| DEER-style | 75.8 | 3,468 | 27% |
| Dynasor-style | 55.6 | 1,033 | 76% |
| **CBA blind ($b=128$)** | **87.5 ± 0.3** | 5,556 | 8% |
| CBA informed ($b=128$) | 84.8 | 4,276 | 40% |
| CBA informed, min. 256 ($b=128$) | 86.4 | 4,199 | 37% |
| **CBA blind, sequential ($b_{\max}=3072$)$^\dagger$** | **87.4 ± 0.4** | **4,455** | **30%** |

*$\pm$ denotes standard deviation across three draft-seed replicates. $^\dagger$Exploratory cost-aware sequential setting selected on calibration.*

### Highlights

- **Exact Error Decomposition:** $\text{Acc}(\text{DART}) - \text{Acc}(\text{AT}) = P(A, D, \neg T) - P(A, \neg D, T)$. On Qwen3-1.7B, DART loses 1.8 points relative to Always-Think (bounded by 2.5% wrong agreed drafts).
- **Accuracy Recovery:** Blind CBA ($b=128$, chosen on calibration) reaches **87.5% ± 0.3** vs. **87.8%** Always-Think and **86.0% ± 0.9** DART, winning on discordant questions across all three seed pairs (8–1, 6–1, 12–1) and cutting seed variance by 3×.
- **Cost-Aware Sequential Variant:** Probing sequentially up to $b_{\max}=3072$ achieves **87.4% ± 0.4** accuracy at **7% fewer total tokens** (30% fewer thinking tokens) than Always-Think.
- **Blind vs. Informed Confirmation (Anchoring):** Showing the draft to the thinking prefix causes severe anchoring—confirming **80%** of wrong drafts ($v_b = 0.80$), compared to **≤ 10%** under blind confirmation ($v_b \le 0.10$).
- **Small-Model Floor (Qwen3-0.6B):** Two NoThink drafts cost ~¼ of a full thinking trace; on Qwen3-0.6B (44% accept rate), CBA recovers roughly half of DART's accuracy loss (72.0% vs. 71.3% DART, 72.6% AT), but draft overhead prevents net token savings below Always-Think.

<p align="center">
  <img src="3_code/cba/results/qwen3-1.7b_math500_fig1_pareto.png" alt="Accuracy vs Tokens Pareto Curve (Qwen3-1.7B)" width="49%">
  <img src="3_code/cba/results/qwen3-1.7b_math500_fig2_confirm.png" alt="Blind vs Informed Confirmation Rates (Qwen3-1.7B)" width="49%">
</p>

---

## Repository Structure

```text
.
├── 1_report/
│   ├── G24_report.pdf              # Final compiled report (ICLR 2025 format)
│   └── latex_source/               # Full LaTeX source, bibliography, figures, generated tables
├── 2_slides/
│   └── G24_slides.pptx             # Project presentation slides
└── 3_code/
    └── cba/
        ├── config.py               # Models, decoding settings, checkpoint grid, paths
        ├── data.py                 # MATH-500, stratified calibration split, GSM8K loaders
        ├── equiv.py                # Unified answer extraction & symbolic equivalence grader
        ├── backend.py              # vLLM / Transformers inference wrapper
        ├── gen_drafts.py           # Stage 2: NoThink draft generation with log-probs
        ├── gen_think.py            # Stage 3: Greedy full thinking traces
        ├── gen_probes.py           # Stage 4: Trial-answer probes across checkpoint grid b
        ├── gen_informed.py         # Stage 5: Informed-confirmation ablation
        ├── simulate.py             # Stage 6: Offline policy simulator (CBA & 9 baselines)
        ├── analyse.py              # Stage 7: Calibration selection, McNemar, bootstrap, plots
        ├── report_tables.py        # LaTeX table/section generator
        ├── build_slides.py         # Programmatic slide deck builder
        ├── make_diagram.py         # Architecture diagram generator
        ├── merge_runs.py           # Multi-GPU / sharded cache merger
        ├── data/                   # MATH-500 & calibration JSONL splits
        ├── results/                # Per-question CSVs, summaries, statistical tests, figures
        ├── kaggle/                 # Kaggle 2×T4 kernel runner scripts
        ├── scripts/                # WSL / Linux setup & run helpers
        ├── tests/                  # Unit tests for equiv.py and simulate.py
        ├── DEVIATIONS.md           # Log of experimental adjustments from the initial plan
        └── README.md               # Detailed code & stage-by-stage reproduction guide
```

---

## Quick Start & Reproduction

### 1. Environment Setup (Linux / WSL2)

```bash
cd 3_code/cba
bash scripts/setup_wsl.sh
source ~/cba-env/bin/activate
python -m pytest tests -q
```

### 2. Data Preparation & Offline Simulation

All methods (CBA variants and 9 baselines) are evaluated deterministically from cached JSONL generations:

```bash
python data.py

# Calibration split (choose b strictly on calibration)
for s in drafts think probes; do python gen_$s.py --model qwen3-1.7b --dataset calib; done
python simulate.py --model qwen3-1.7b --dataset calib
python analyse.py  --model qwen3-1.7b --dataset calib --choose-b

# Test set (MATH-500)
for s in drafts think probes informed; do python gen_$s.py --model qwen3-1.7b --dataset math500; done
python simulate.py --model qwen3-1.7b --dataset math500
python analyse.py  --model qwen3-1.7b --dataset math500 --b 128
```

Use `--model qwen3-0.6b` for Qwen3-0.6B. See [`3_code/cba/README.md`](3_code/cba/README.md) for sharded Kaggle execution, report table generation, slide building, and LaTeX compilation.

---

## Report & Slides

- **Paper:** [`1_report/G24_report.pdf`](1_report/G24_report.pdf)
- **Slides:** [`2_slides/G24_slides.pptx`](2_slides/G24_slides.pptx)
