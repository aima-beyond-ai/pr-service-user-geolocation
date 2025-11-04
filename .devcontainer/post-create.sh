#!/usr/bin/env bash
set -euo pipefail

echo "[devcontainer] ===== START ====="
echo "[devcontainer] Workdir: $(pwd)"
echo "[devcontainer] Whoami: $(whoami)"

# 0) Limpiar venv previa incompleta
if [ -d ".venv" ]; then
  echo "[devcontainer] Removing existing .venv to avoid partial state..."
  rm -rf .venv
fi

# 1) Deps de sistema
echo "[devcontainer] Installing system deps..."
sudo apt-get update -y
sudo apt-get install -y --no-install-recommends \
  python3-venv \
  python3-dev \
  build-essential \
  pkg-config \
  portaudio19-dev \
  libsndfile1 \
  curl ca-certificates

# 2) Python binario
PYBIN="$(command -v python3 || true)"
if [ -z "${PYBIN}" ]; then
  echo "[devcontainer] ERROR: python3 no encontrado en el contenedor" >&2
  exit 1
fi
echo "[devcontainer] Python: $(${PYBIN} -V)"

# 3) Crear venv
echo "[devcontainer] Creating virtualenv at .venv ..."
"${PYBIN}" -m venv .venv || "${PYBIN}" -m venv --without-pip .venv

if [ ! -x ".venv/bin/python" ]; then
  echo "[devcontainer] ERROR: .venv/bin/python no existe tras crear venv" >&2
  ls -la .venv || true
  exit 1
fi

# 4) ensurepip / upgrade pip
.venv/bin/python -m ensurepip --upgrade || true
.venv/bin/python -m pip install --upgrade pip setuptools wheel

# 5) Instalar deps Python con PEP517
export PIP_USE_PEP517=1
echo "[devcontainer] Installing Python deps (PEP517 enabled)..."

# 6) Instala dependencias
if [ ! -f requirements.txt ]; then
  echo "[devcontainer] ERROR: requirements.txt no encontrado en el contenedor..." >&2
  exit 1
fi
.venv/bin/python -m pip install -r requirements.txt

# 7) Health check
echo "[devcontainer] Health check (import modules) ..."
.venv/bin/python - <<'PY'
import numpy
print("HEALTH-CHECK: OK - imports working")
PY

echo "[devcontainer] ===== DONE ====="
echo "[devcontainer] Interpreter ready at: .venv/bin/python"
echo "[devcontainer] Tip: en VS Code selecciona .venv/bin/python como intérprete"