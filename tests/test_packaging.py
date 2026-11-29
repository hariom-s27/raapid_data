"""Packaging and hygiene: what goes into codebase.zip, and what must never be in the repository."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import build_zip  # noqa: E402


def test_zip_file_list_excludes_data_index_and_secrets_file():
    rels = [str(rel).replace('\\', '/') for _, rel in build_zip.files()]
    assert 'run_eval.sh' in rels and 'finrag/pipeline.py' in rels and 'requirements.lock.txt' in rels
    for rel in rels:
        assert not rel.startswith(('data/', 'artifacts/', 'logs/', '.git/', '.venv/')), rel
        assert not rel.endswith(('.pkl', '.pyc', '.pdf', '.zip')) and rel != '.env', rel


def test_secret_pattern_catches_keys():
    # the samples are assembled at run time so this file itself never contains a key-shaped string
    q = '"'
    for leaked in ('api_key = ' + q + 'abcd1234' * 3 + q, 'sk-' + 'ant-api03-AbCdEfGh12345678', 'TOKEN: ' + q + 'ZZZZ1111' * 3 + q,
                   'hf' + '_abcdefghijklmnopqrstuvwx'):
        assert build_zip.SECRET.search(leaked), leaked
    for clean in ('api_key = os.environ.get("X")', 'prompt_tokens: 0', 'the secret of good tables', 'token counts may be 0'):
        assert not build_zip.SECRET.search(clean), clean


def test_no_credentials_or_machine_paths_in_shipped_files():
    for path, rel in build_zip.files():
        if path.suffix not in ('.py', '.md', '.yaml', '.sh', '.ps1', '.txt', '.toml', '.json', '.ini', '.example'):
            continue
        if rel.parts[0] in ('eval', 'tools') or rel.name == 'ASSIGNMENT_README.md':
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        assert not build_zip.SECRET.search(text), f'possible credential in {rel}'
        assert not re.search(r'/home/[a-z]+/|/Users/[A-Za-z]+/|C:\\\\Users', text), f'machine path in {rel}'


def test_requirements_are_pinned():
    for name in ('requirements.txt', 'requirements.lock.txt'):
        lines = [ln.split('#')[0].strip() for ln in (ROOT / name).read_text(encoding='utf-8').splitlines()]
        lines = [ln for ln in lines if ln]
        assert lines and all('==' in ln for ln in lines), name


def test_zip_is_refused_and_removed_when_a_key_is_planted(tmp_path, monkeypatch):
    """audit finding 7: the build reported the credential but left the zip on disk"""
    repo = tmp_path / 'repo'
    (repo / 'finrag').mkdir(parents=True)
    for name in ('run_eval.sh', 'README.md', 'requirements.txt'):
        (repo / name).write_text('x\n', encoding='utf-8')
    (repo / 'finrag' / 'pipeline.py').write_text('x = 1\n', encoding='utf-8')
    monkeypatch.setattr(build_zip, 'ROOT', repo)
    out = tmp_path / 'codebase.zip'
    assert build_zip.main(['--out', str(out)]) == 0 and out.exists()
    (repo / 'finrag' / 'leak.py').write_text('KEY = "sk-' + 'ant-api03-AbCdEfGh1234567890"\n', encoding='utf-8')
    assert build_zip.main(['--out', str(out)]) == 1 and not out.exists()


def test_tools_unchanged():
    """RAAPID's metric code is used as shipped: the four files hash to what the assignment ZIP contained"""
    import hashlib
    expected = {'evaluate_dev.py': '768cadbf6d1ac9c3ce7afe9d9fd452834a75286ab584b5add9bdb528d6725d9e', 'evidence_metrics.py': '0588a3d4b2e7a7192499e6525bf1b37c637a103ac6192e919ce9d9bb7c1ba210', 'highlight_evidence.py': 'beb3c2e462959b243e2edf22b124ae1616687d1b70d02df0f47f38f560d247ef', 'rag_metrics.py': 'b9433632b9a59f96d70b6e8ed0871c6f8c7f36ff25ab021c3291021fe85ee0a7'}
    for name, digest in expected.items():
        assert hashlib.sha256((ROOT / 'tools' / name).read_bytes()).hexdigest() == digest, name
