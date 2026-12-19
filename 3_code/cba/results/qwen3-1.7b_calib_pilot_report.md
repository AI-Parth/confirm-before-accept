## Pilot (qwen3-1.7b, 150 calibration problems)

| Quantity | Value |
|---|---|
| AT accuracy | 88.7 |
| NT accuracy (mean ± sd over 3 seeds) | 70.0 ± 2.9 |
| DART K=2 accuracy (mean ± sd over 3 pairs) | 87.3 ± 1.8 |
| DART − AT | -1.3 |
| Accept rate P(A) (mean over pairs) | 0.660 |
| π0 = P(D given A) | 0.956 |
| Four-cell on accepts, pair 01: D∧T / D∧¬T / ¬D∧T / ¬D∧¬T | 95 / 2 / 3 / 2 |
| Mean thinking length (tokens) | 3002 (median 3027) |
| Traces hitting the 4,096 cap | 38.0% |
| Traces with repetition loops | 1.3% |
| Throughput, drafts (vllm, NVIDIA GeForce RTX 5070 Laptop GPU) | 1181 tok/s (60 items, 18s) |
| Throughput, think (vllm, NVIDIA GeForce RTX 5070 Laptop GPU) | 359 tok/s (10 items, 78s) |
| Throughput, think (vllm, NVIDIA GeForce RTX 5070 Laptop GPU) | 356 tok/s (10 items, 82s) |
| Throughput, probes (vllm, NVIDIA GeForce RTX 5070 Laptop GPU) | 26 tok/s (75 items, 53s) |
| Throughput, probes (vllm, NVIDIA GeForce RTX 5070 Laptop GPU) | 23 tok/s (75 items, 59s) |
| Throughput, drafts (vllm, NVIDIA GeForce RTX 5070 Laptop GPU) | 1828 tok/s (840 items, 277s) |
| Throughput, think (vllm, NVIDIA GeForce RTX 5070 Laptop GPU) | 370 tok/s (140 items, 1377s) |
| Throughput, probes (vllm, NVIDIA GeForce RTX 5070 Laptop GPU) | 264 tok/s (1133 items, 94s) |
| Throughput, think_extend (vllm, NVIDIA GeForce RTX 5070 Laptop GPU) | 77 tok/s (1 items, 63s) |

### Confirmation by checkpoint (blind, mean over 3 pairs)

| b | u_b | v_b | u_b / v_b | π_b | confirm rate | CBA acc | CBA tokens |
|---|---|---|---|---|---|---|---|
| 128 | 0.237 | 0.122 | 1.94 | 0.972 | 0.233 | 88.2 | 4340 |
| 256 | 0.275 | 0.056 | 4.95 | 0.987 | 0.266 | 88.4 | 4336 |
| 384 | 0.451 | 0.056 | 8.12 | 0.992 | 0.435 | 88.4 | 4184 |
| 512 | 0.550 | 0.067 | 8.25 | 0.994 | 0.529 | 88.4 | 4048 |
| 768 | 0.779 | 0.067 | 11.69 | 0.995 | 0.748 | 88.4 | 3766 |
| 1024 | 0.867 | 0.067 | 13.00 | 0.996 | 0.832 | 88.4 | 3722 |
| 1536 | 0.933 | 0.233 | 4.00 | 0.993 | 0.899 | 88.9 | 3902 |
| 2048 | 0.962 | 0.000 | inf | 1.000 | 0.919 | 88.7 | 4126 |
| 3072 | 0.976 | 0.233 | 4.18 | 0.993 | 0.939 | 88.7 | 4488 |
| 4096 | 0.990 | 0.356 | 2.78 | 0.986 | 0.959 | 88.7 | 4785 |
| 6144 | 0.990 | 0.356 | 2.78 | 0.986 | 0.959 | 88.7 | 4785 |

Reference tokens: AT 3614, DART 2711.

**Rule-based reading (plan §8):** No row matches exactly: DART is 1.3 points below AT (< 3; sd over pairs 1.8), so the paper's gap is not clearly reproduced -> nearest rule is Row 4 (rerun at 8,192 cap). Row 5: 38% of traces hit the cap and 1.3% loop (> 15% combined) -> plan says switch thinking to T=0.6; if the cause is the cap rather than loops, raising the cap is the remedy.