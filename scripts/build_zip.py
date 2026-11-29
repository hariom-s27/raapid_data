"""codebase.zip: the repository without the corpus, the index, logs and caches. Checks the 100 MB limit, that no
data file slipped in, and that no file looks like it holds a credential.

    python scripts/build_zip.py --out ../codebase.zip
"""
import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {'data', 'artifacts', 'logs', '.git', '.venv', 'venv', '__pycache__', '.pytest_cache', '.ruff_cache', 'runs',
             'sample_submission'}
SKIP_FILES = {'Problem_Statement.pdf', '.env', 'preds.jsonl', 'dev_preds.jsonl'}
SKIP_SUFFIX = {'.pyc', '.pkl', '.zip', '.pdf'}
SECRET = re.compile(r'sk-ant-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|hf_[A-Za-z0-9]{20,}|'
                    r'(?:api[_-]?key|secret|token)\s*[=:]\s*["\'][A-Za-z0-9_\-]{16,}["\']', re.I)


def files():
    for p in sorted(ROOT.rglob('*')):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]) or rel.name in SKIP_FILES or p.suffix in SKIP_SUFFIX:
            continue
        yield p, rel


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(ROOT.parent / 'codebase.zip'))
    a = ap.parse_args(argv)
    out = Path(a.out)
    n, problems = 0, []
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p, rel in files():
            if p.suffix in ('.py', '.md', '.yaml', '.yml', '.sh', '.ps1', '.txt', '.toml', '.json', '.example', '.ini'):
                text = p.read_text(encoding='utf-8', errors='replace')
                if SECRET.search(text):
                    problems.append(f'possible credential in {rel}')
            z.write(p, str(Path('codebase') / rel))
            n += 1
    size = out.stat().st_size
    print(f'{out}: {n} files, {size / 1e6:.2f} MB')
    if size > 100e6:
        problems.append('zip is over 100 MB')
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        if any('/data/' in x or x.endswith('.pkl') for x in names):
            problems.append('data or index file inside the zip')
        for must in ('codebase/run_eval.sh', 'codebase/README.md', 'codebase/requirements.txt', 'codebase/finrag/pipeline.py'):
            if must not in names:
                problems.append(f'missing {must}')
    for p in problems:
        print('PROBLEM:', p)
    if problems:
        out.unlink()                         # a refused zip must not be left where it could be uploaded
        print(f'{out} was NOT written')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
