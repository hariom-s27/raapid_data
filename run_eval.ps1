# Answer every question in a JSONL file (Windows PowerShell).
#   .\run_eval.ps1 --input data\test.jsonl --output preds.jsonl
# Not run on Windows by the author's build machine; see docs/SETUP_WINDOWS.md.
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot

if ($env:FINRAG_PYTHON) { $py = $env:FINRAG_PYTHON }
elseif (Test-Path "$here\.venv\Scripts\python.exe") { $py = "$here\.venv\Scripts\python.exe" }
else { $py = "python" }

& $py -c "import fitz, pydantic, yaml" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "[finrag] Python packages are missing. Run:  $py -m pip install -r $here\requirements.lock.txt"
    exit 3
}
if (-not $env:PYTHONHASHSEED) { $env:PYTHONHASHSEED = "0" }
if ($env:PYTHONPATH) { $env:PYTHONPATH = "$here;$env:PYTHONPATH" } else { $env:PYTHONPATH = $here }
& $py -m finrag.cli run @args
exit $LASTEXITCODE
