# Deviations from the project plan

Every departure from `Confirm-Before-Accept Project Plan (AI60213).pdf`, with reason and time (IST).

| When | What | Why |
|---|---|---|
| Wed 11 Nov | `equiv.py` is our own normaliser (Hendrycks `strip_string` + additions + sympy numeric fallback); DART's `answer_extraction.py` not reused. | DART's extractor falls back to "last number in text" when there is no `\boxed{}`, so two unboxed drafts can "agree"; no interval/tuple/`\text{}` handling. Plan §5 allows this fallback. 57 unit tests in `tests/test_equiv.py`. |
| Wed 11 Nov | No answer (no `\boxed{}`) is never equivalent to anything, including another missing answer. | Prevents unboxed drafts counting as agreement. |
| Wed 11 Nov | vLLM is used through the offline `LLM.generate` engine with raw token-id prompts, not an HTTP completions server. | Same semantics as the completions endpoint (no chat template applied by the server), simpler on Kaggle. |
| Wed 11 Nov | The thinking prompt is prefilled with `<think>\n`; `think_token_ids` are the tokens after it. A trace counts as truncated if `</think>` was not produced within 4,096 tokens; then `\n</think>\n\n` is forced and the answer generated. | Makes "first b thinking tokens" unambiguous and lets probes reuse the exact stored ids. |
| Wed 11 Nov ~18:40 | **Informed ablation: an extra arm `informed256`.** With the plan's prefill ("A quick attempt gave the answer X. Let me verify this carefully from scratch."), Qwen3-1.7B closes thinking immediately in every case (mean 1 thinking token; 0 probes possible) and re-answers in the answer phase: on MATH-500 it adopted 10 of the 12 wrong drafts it was shown (fixed 1) and broke 9 of 287 correct ones; calibration 8/14 anchored. The plan's arm is kept and reported as is. Added arm: same prefill, `</think>` forbidden for the first 256 generated tokens (vLLM `min_tokens`), so that informed *confirmation* by a thinking prefix can actually be measured. | The plan's arm answers "does telling the model the draft anchor it?" (yes, strongly) but cannot test confirmation by a thinking prefix since no thinking happens. The variant is cheap (~minutes on Kaggle) and is labelled as a deviation everywhere it appears. |
| Wed 11 Nov ~18:10 | **Hardware/precision per cache.** Drafts: RTX 5070 laptop, bf16 (both models). Thinking + probes: Kaggle T4, fp16 — except the 1.7B *calibration pilot* traces, whose first ≤4,096 tokens were generated on the laptop (bf16) and extended to 8,192 on T4 (fp16). All MATH-500 thinking for a given model comes from one hardware/precision (T4, fp16). | Greedy decoding is deterministic per hardware/precision but not across them; the mixed calibration traces are still valid greedy-ish traces and only affect the choice of b, never the test numbers. Stated in the report's setup. |
| Wed 11 Nov ~18:10 | Compute: second Kaggle account (teammate) added; up to two kernels per account run in parallel. 1.7B main job on account 1; 0.6B split into calibration and MATH-500 kernels on account 2; informed ablation on account 1's second slot. | Wall-clock. |
| Wed 11 Nov ~17:40 | **Go/no-go decision after the pilot.** Pilot at 4,096 cap (150 calibration problems, 1.7B; full output in `results/pilot_1.7b_cap4096_log.txt`): AT 88.7, DART K=2 87.3 ± 1.8 (gap -1.3, not the paper's -7.5), accept rate 0.66, π0 0.956, four-cell on accepts (pair 01) D∧T 95 / D∧¬T 2 / ¬D∧T 3 / ¬D∧¬T 2; u_b/v_b 8–13 at b = 384–1,024; 38% of traces hit the 4,096 cap, 0.7% loop. Decision: follow plan §8 row 4 ("failure did not reproduce at 4,096 → rerun with 8,192 cap") and **raise the thinking cap to 8,192 for all runs**; keep greedy thinking. | Row 5 ("> 15% loop or hit the cap → sample thinking at T=0.6") also fires, but its trigger here is the cap (38%) not loops (0.7%); sampling does not shorten long correct reasoning, while the cap handicaps AT exactly on the hard questions where false accepts would show. DART's headline uses 16,384. Truncated pilot traces are *extended* from 4,096 to 8,192 rather than regenerated (identical under greedy decoding); probes at b ≤ 3,072 are unchanged because prefixes are identical. |
| Wed 11 Nov ~17:40 | Checkpoint grid extended with b = 4,096 and 6,144. | With an 8,192 cap, the DEER-/Dynasor-style and sequential baselines would otherwise stop probing at 3,072. b for CBA is still chosen on calibration only. |
| Wed 11 Nov ~17:40 | Compute split: Kaggle 2×T4 runs thinking + probes (long sequences need the 16 GB KV cache); the laptop runs drafts (short sequences, ~1,800 tok/s) and the 0.6B pilot. | Laptop KV cache fits only ~1 sequence at a 10k context. |
| Wed 11 Nov ~17:00 | **Probe cut rule bounded to 64 tokens.** Plan: cut back to the last newline at or before b. Now: last newline within 64 tokens of b, else last sentence end within 64 tokens, else b exactly. `cut_kind` is stored per probe. | On the 10 test traces, unbounded newline cuts removed up to 1,088 tokens (newline-free stretches), collapsing b = 768/1024/1536 onto the same 448-token prefix for one question, making grid points duplicates. The bound keeps the plan's aim (avoid cutting mid-expression) while keeping b meaningful. Median cut was ~35 tokens, so most probes are unchanged. |
| Wed 11 Nov | Probe cost `n_tokens` counts tokens up to the brace closing `\boxed{`; `n_generated` (up to 32) is also stored. | A deployed probe stops at the closing brace. Either can be used in the simulator. |
| Wed 11 Nov ~16:50 | **Answer cap after thinking raised from 512 to 1,536 tokens.** | On the first 10 calibration questions, 4/10 answers hit 512 tokens before reaching `\boxed{}` (Qwen3 re-derives the solution after `</think>`), giving AT 6/10 on Level-1 problems. Regenerated with a 2,048 cap, they needed 548, 569, 585 and 853 tokens and all 4 were correct. 1,536 is the most that fits a 6,144 context next to 4,096 thinking tokens. DART's repo has no separate answer cap (4,096 total). Answers that finish early cost the same. |
| Wed 11 Nov | vLLM on WSL needs `CUDA_HOME` set to the pip CUDA toolkit and `VLLM_USE_FLASHINFER_SAMPLER=0` (FlashInfer's sampler JIT build fails); `max_model_len` 6,144, `gpu_memory_utilization` 0.72 on the 8 GB laptop. | Set in `scripts/wsl_run.sh`. The torch sampler implements the same temperature / top-p sampling. |
| Wed 11 Nov | Pilot rows are a stratified half of the calibration set and share its cache files. | Pilot generations are reused for the 300-problem calibration run (resumable stages skip done ids). |

## Resolved: plan vs. DART paper vs. DART repository (Wed 11 Nov ~17:25)

Checked against the paper (arXiv 2606.23181v3, Appendix E): drafts T=0.6, top-p 0.95, 1,024 tokens, `enable_thinking=false`; escalation greedy with a 16,384-token thinking cap. **The plan matches the paper**; only the public repo's defaults differ (table below, kept for the record). Decision: keep the plan's settings. Our 4,096 cap equals the paper's strict-budget sweep (Appendix C), as the plan states.

Related-work check done early (Wed ~17:25 rather than Thu morning):
- DART Appendix G "self-verification": Qwen3-8B in **NoThink** mode judges its own draft yes/no; detects 22.2% of wrong drafts (precision 0.638, recall 0.841). Different from CBA (Think-mode prefix, blind, answer comparison rather than a verdict). Cited as motivation.
- arXiv 2609.09989 (Mo, Zhao, Geng), "Stable Answers, Unfinished Reasoning: Why Self-Consensus Is Not a Safe Early-Exit Signal": agreement among probes *within one thinking trace* fails as an exit signal (consensus-termination gap). CBA's anchor is external and formed before thinking. Added to related work.
- No paper found that uses NoThink draft agreement as the exit criterion inside thinking (two extended searches). Not proof of novelty; worded as "to our knowledge".

The public DART repo (`dart/config.py`, `dart/sc_router.py`) differs from the paper:

| Setting | Plan | DART repo default |
|---|---|---|
| Draft temperature | 0.6, top-p 0.95 | 0.7 (no top-p set) |
| Draft max tokens | 1,024 | 512 |
| Think decoding | greedy | temperature 0.6 |
| Answer max tokens | 4,096 thinking + 512 answer | 4,096 total |
| Routing | accept if K=2 agree, else think | K=2 unanimity, else **sample a 3rd draft and accept a 2-of-3 majority**, else think |
| Prompt | problem + "Put your final answer within \boxed{}." | raw question (template not shown in repo) |

The plan's values are used unchanged until the team decides. The 2-of-3 escalation can be computed offline from the cached drafts as an extra baseline ("DART repo variant") at no GPU cost; proposal below.

## Proposals

- Add "DART (repo variant: K=2, escalate to 2-of-3 majority)" as a simulator baseline. No new generation needed.

## 0.6B results vs paper (~22:10 IST, Nov 11)
- Qwen3-0.6B MATH-500: ours AT 71.2 / NT 48.3 / DART 70.2 vs paper 56.0 / 38.5 / 54.0. Our numbers are ~15 points higher across all three methods even with a smaller think cap (8192 vs 16384). Probable causes: greedy thinking (the paper samples), our equivalence function, and our answer-format prompt. Reported as-is; the comparisons in the paper are within our own setup.
- b for 0.6B fixed on calibration by the pre-registered rule (smallest b within 1 pt of AT) = 128, although b=512 is cheaper on calibration. Not changed after seeing MATH-500.

## 1.7B main results and the b-selection rule (~00:40 IST, Nov 12)
- Kaggle cba-17b-main completed in ~6.4 h; all 300 calib + 500 MATH-500 traces merged (93 pilot traces kept at cap 4096 because they ended naturally before it; none truncated). The laptop backup run (runs_laptop/, 192 traces) was stopped and is not used.
- Pre-registered rule (smallest b within 1 pt of AT on calibration) picks b=128 for both models, because every b is within 1 pt. That rule ignores cost; at b=128 CBA costs more tokens than AT (1.7B: 5,567 vs 4,774). The rule is kept as the primary result.
- Post-hoc, labelled with a dagger in the tables: a cost-aware rule (cheapest setting within 1 pt of AT on calibration) picks sequential CBA with b_max=3072 for 1.7B (calib 86.8 / 4,398 tokens vs AT 87.0 / 4,887). We chose to look at this rule after seeing the MATH-500 numbers for b=128, so it is reported as exploratory, not confirmatory. MATH-500: 86.0 / 4,468 vs AT 86.0 / 4,774. The same rule finds no setting cheaper than AT for 0.6B.
- ConfGate tau and FixedBudget b fixed on calibration: 1.7B tau=0.7, b=6144; 0.6B tau=0.95, b=6144 (for 1.7B no setting within 1 pt; most accurate taken).

## Grader fix after results (~01:30 IST, Nov 12)
- While picking report examples, two "wrong" agreed drafts turned out to be grader misses (`4210_5` vs gold `4210_{5}`; `[-2, 7]` vs gold `x \in [-2,7]`). An audit of every answer judged wrong that shares characters with the gold found more: missing base subscripts, `\frac{270}7`, `a/b` vs `\frac{a}{b}` inside matrices, a named left-hand side (`\mathbf{v} = ...`, `(a,b) = ...`), chained equalities ending in a number, letter case of word answers, and `(C) Plane`.
- equiv.py fixed for all of these, with 14 new unit cases (including 5 must-not-match guards); 75 tests pass. Grading, draft agreement and confirmation all use the same function, so everything was re-simulated from the unchanged caches.
- Effect: MATH-500 accuracies rose by up to 1.8 points (1.7B AT 86.0 -> 87.8); calibration choices (b=128, tau, fixed b, post-hoc b_max=3072) unchanged; conclusions unchanged. One MATH-500 question (precalculus/452, drafts `(E) Hyperbola` and `E`) newly agreed and lacked informed runs; both informed arms were generated for it on the laptop.
