#!/usr/bin/env bash
# One-time environment setup for WSL2 / Linux (laptop). Kaggle uses scripts/kaggle_setup.sh.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
[ -d "$HOME/cba-env" ] || uv venv "$HOME/cba-env" --python 3.12 --seed -q
source "$HOME/cba-env/bin/activate"
uv pip install vllm transformers datasets sympy scipy pandas matplotlib pytest
python -c "import torch,vllm,transformers;print('torch',torch.__version__,'cuda',torch.version.cuda,'vllm',vllm.__version__,'transformers',transformers.__version__,'cap',torch.cuda.get_device_capability())"
