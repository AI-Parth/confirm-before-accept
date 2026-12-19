#!/usr/bin/env bash
set -e
export PATH="$HOME/.local/bin:$PATH"
source "$HOME/cba-env/bin/activate"
uv pip install -q python-pptx defusedxml lxml Pillow
