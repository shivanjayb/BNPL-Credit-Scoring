#!/usr/bin/env bash
# Set up whatever is missing, then run the API and dashboard on one port.
#   ./start.sh          start with an empty history
#   ./start.sh --demo   fill an empty history with demo activity first
set -euo pipefail
cd "$(dirname "$0")"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check -r requirements.txt
# metrics.json is in git and model.joblib is not, so newer metrics mean a stale model
if [ ! ml/artifacts/model.joblib -nt ml/artifacts/metrics.json ]; then
  .venv/bin/python ml/fetch_data.py || echo "Training on synthetic data instead."
  PYTHONWARNINGS=ignore .venv/bin/python ml/train.py
fi
(cd frontend && npm install --no-audit --no-fund --loglevel=error && npm run build)
if [ "${1:-}" = "--demo" ]; then
  .venv/bin/python -m backend.app.seed || echo "Keeping the existing history."
fi
echo "Open http://localhost:${PORT:-8000}"
exec .venv/bin/uvicorn backend.app.main:app --port "${PORT:-8000}"
