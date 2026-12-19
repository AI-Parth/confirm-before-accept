#!/usr/bin/env bash
# Run a command inside the project venv from Windows:  wsl -d Ubuntu -- bash scripts/wsl_run.sh <cmd...>
source "$HOME/cba-env/bin/activate"
cd "$(dirname "$0")/.."
export HF_HOME="$HOME/.cache/huggingface" TOKENIZERS_PARALLELISM=false
# CUDA toolkit from torch's pip wheels (vLLM JIT kernels need nvcc; WSL has no system toolkit)
CUDA_PIP="$(python -c 'import nvidia,os;print(os.path.join(list(nvidia.__path__)[0],"cu13"))' 2>/dev/null)"
if [ -x "$CUDA_PIP/bin/nvcc" ]; then
  export CUDA_HOME="$CUDA_PIP" PATH="$CUDA_PIP/bin:$PATH"
fi
export VLLM_USE_FLASHINFER_SAMPLER=0   # FlashInfer sampler JIT fails on WSL; torch sampler is equivalent
exec "$@"
