#!/usr/bin/env bash
# Clean-room proof: unzip codebase.zip somewhere empty, add the data folder, make a fresh virtualenv from the lock
# file, run the tests, build the index, run dev, and compare with a reference predictions file.
#   bash scripts/clean_room.sh /path/to/codebase.zip /path/to/data /path/to/reference_dev_preds.jsonl [workdir]
set -euo pipefail
ZIP="$(realpath "$1")"; DATA="$(realpath "$2")"; REF="$(realpath "$3")"; WORK="${4:-$(mktemp -d)}"
PYBIN="${PYTHON:-python3.11}"
rm -rf "$WORK" && mkdir -p "$WORK" && cd "$WORK"
unzip -q "$ZIP"
cd codebase
ln -s "$DATA" data
"$PYBIN" -m venv .venv
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.lock.txt
echo "== packages"; .venv/bin/python -m pip list --format=freeze --disable-pip-version-check | grep -v -i '^pip=\|^setuptools=' | tr '\n' ' '; echo
echo "== tests"; .venv/bin/python -m pytest tests -q 2>&1 | tail -2
echo "== dev run"; bash run_eval.sh --input data/dev.jsonl --output dev_preds.jsonl 2>&1 | tail -1
echo "== RAAPID scorer"; .venv/bin/python tools/evaluate_dev.py --preds dev_preds.jsonl 2>&1 | grep -E 'acc_overall|abstain_f1|irr |citation_recall|evidence_f1' | head -8
echo "== compare with reference"
.venv/bin/python - "$REF" <<'PY'
import json, sys
a = [json.loads(l) for l in open('dev_preds.jsonl')]
b = [json.loads(l) for l in open(sys.argv[1])]
strip = lambda r: {k: v for k, v in r.items() if k != 'latency_ms'}
same = sum(1 for x, y in zip(a, b) if strip(x) == strip(y))
print(f'{same} of {len(a)} rows identical apart from latency (reference has {len(b)} rows)')
sys.exit(0 if same == len(a) == len(b) else 1)
PY
echo "== index"; .venv/bin/python -c "import json; m=json.load(open('artifacts/index_meta.json')); print(m['index_sha256'], m['index_build_time_s'], 's', m['build_workers'], 'workers')"
echo "clean room: $WORK"
