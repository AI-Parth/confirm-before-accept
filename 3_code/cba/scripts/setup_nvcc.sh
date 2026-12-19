#!/usr/bin/env bash
# vLLM's JIT kernels need a CUDA toolkit (nvcc) on WSL; install it from NVIDIA's pip wheels.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
source "$HOME/cba-env/bin/activate"
CU=$(python -c "import torch;print(torch.version.cuda.split('.')[0])")
uv pip install "nvidia-cuda-nvcc==${CU}.*" "nvidia-cuda-crt==${CU}.*" "nvidia-cuda-runtime==${CU}.*" ninja 2>&1 | tail -4
find "$HOME/cba-env" -name nvcc -type f
