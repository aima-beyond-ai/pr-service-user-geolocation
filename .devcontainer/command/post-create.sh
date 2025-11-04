#!/usr/bin/env bash
set -euo pipefail

echo "[devcontainer] ===== START ====="
echo "[devcontainer] Workdir: $(pwd)"
echo "[devcontainer] Whoami: $(whoami)"

if [ -d ".venv" ]; then
  rm -rf .venv
fi

python -m venv .venv || python -m venv --without-pip .venv
if [ ! -x ".venv/bin/python" ]; then
  ls -la .venv || true
  exit 1
fi

.venv/bin/python -m ensurepip --upgrade || true
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install -r requirements.txt

echo "[devcontainer] ===== DONE ====="