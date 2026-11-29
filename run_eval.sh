#!/usr/bin/env bash
# Answer every question in a JSONL file.
#   bash run_eval.sh --input data/test.jsonl --output preds.jsonl
# The first run builds the index from data/corpus (a minute or two on CPU); later runs reuse it.
# Optional: --workers N (default 8), --preset NAME, --traces FILE, --run-log FILE, --data-dir DIR.
# Paths are relative to the folder you call it from. "data/..." also resolves against this repository.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -n "${FINRAG_PYTHON:-}" ]; then PY="$FINRAG_PYTHON"
elif [ -x "$HERE/.venv/bin/python" ]; then PY="$HERE/.venv/bin/python"
elif [ -x "$HERE/.venv/Scripts/python.exe" ]; then PY="$HERE/.venv/Scripts/python.exe"
elif command -v python3 >/dev/null 2>&1; then PY="python3"
else PY="python"; fi

if ! "$PY" -c "import fitz, pydantic, yaml" >/dev/null 2>&1; then
  echo "[finrag] Python packages are missing. Run:  $PY -m pip install -r $HERE/requirements.lock.txt" >&2
  exit 3
fi

# fixed hash seed: set and dict ordering never decides an answer, and this makes that easy to check
export PYTHONHASHSEED="${PYTHONHASHSEED:-0}"
export PYTHONPATH="$HERE${PYTHONPATH:+:$PYTHONPATH}"
exec "$PY" -m finrag.cli run "$@"
