# Running on Windows

Status: **not verified**. The system was built and measured on Linux (Python 3.11). The steps below are the expected
path; nothing in the code is Linux-specific (paths go through `pathlib`, files are written as UTF-8 with `\n`).

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock.txt
# copy RAAPID's data\ folder (corpus\, corpus_index.jsonl, dev.jsonl, test.jsonl) into the repository root
.\run_eval.ps1 --input data\test.jsonl --output preds.jsonl
```

If PowerShell blocks the script: `powershell -ExecutionPolicy Bypass -File .\run_eval.ps1 --input data\test.jsonl --output preds.jsonl`.

Git Bash also works: `bash run_eval.sh --input data/test.jsonl --output preds.jsonl` (the script looks for
`.venv/Scripts/python.exe`).

Known differences to expect:
- The index build uses a process pool. On Windows each worker starts a fresh interpreter, so the build takes longer
  than the 76 s measured on Linux. If the pool fails to start, set `build_workers: 1` in `config.yaml`.
- Latency numbers will differ. Answers will not: the index digest (`artifacts/index_meta.json`, `index_sha256`) does
  not depend on the number of workers, and the answers do not depend on thread timing.
- PyMuPDF 1.26.7 ships a Windows wheel for Python 3.11; no compiler is needed.
