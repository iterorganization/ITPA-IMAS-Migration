#!/usr/bin/env bash
# Runs once when the codespace is created (devcontainer.json postCreateCommand).
set -euo pipefail
cd "$(dirname "$0")/.."

python -m pip install --upgrade pip
# SimDB from GitHub rather than PyPI: the server runs a recent SimDB build and the PyPI release lags behind.
python -m pip install "git+https://github.com/iterorganization/SimDB.git"
# This package plus the notebook extras (matplotlib, scipy, ipykernel); imas-python pulls in imas-core.
python -m pip install -e '.[notebooks]'

mkdir -p notebooks/figs  # some notebooks save their figures here

# A named Jupyter kernel for this Python, the first choice in VS Code's "Select Kernel".
python -m ipykernel install --user --name itpa --display-name "ITPA notebooks (Python 3.12)"

bash .devcontainer/setup-simdb-remote.sh
