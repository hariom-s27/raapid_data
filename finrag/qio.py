"""Reading question files and writing predictions.

`read_questions` is the only place in the package that opens a question file. It keeps `query_id` and `question`
and discards every other field, so gold fields in a labelled file cannot reach the pipeline (tests/test_no_leak.py).
"""
from __future__ import annotations

import json
from pathlib import Path


def read_questions(path):
    """[(query_id, question)] in file order"""
    out = []
    with open(Path(path), encoding='utf-8-sig') as f:          # utf-8-sig: a byte-order mark is accepted and dropped
        for n, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f'{path}: line {n} is not valid JSON ({exc.msg})') from None
            if not isinstance(obj, dict) or 'query_id' not in obj or 'question' not in obj:
                raise ValueError(f'{path}: line {n} needs "query_id" and "question"')
            out.append((str(obj['query_id']), str(obj['question'])))
    ids = [q for q, _ in out]
    if len(ids) != len(set(ids)):
        raise ValueError(f'{path}: duplicate query_id')
    return out


def write_jsonl(path, rows):
    path = Path(path)
    if path.parent and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    tmp.replace(path)
