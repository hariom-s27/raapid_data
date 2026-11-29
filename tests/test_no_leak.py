"""Inference never sees gold fields. Three independent checks:
  1. no module of the package mentions a gold field name;
  2. the question reader drops every field except query_id and question;
  3. predictions on dev are identical when the gold fields are stripped from the file first (needs the corpus)."""
import ast
import json
from pathlib import Path

import pytest

from finrag.batch import run_batch
from finrag.qio import read_questions

ROOT = Path(__file__).resolve().parent.parent
GOLD_FIELDS = ('gold_answer', 'gold_doc_ids', 'gold_pages', 'stale_value', 'injection_canary', 'answer_kind',
               'answer_type', 'subcategory', 'should_abstain', 'adversarial_spans')
# "evidence", "category" and "unit" are also gold field names, but they are ordinary words too ("evidence" is an
# output field). For those the check is on dictionary reads: no code may index or .get() them from a question row.
AMBIGUOUS = ('evidence', 'category', 'unit')


def _sources():
    return sorted((ROOT / 'finrag').glob('*.py'))


def test_package_never_names_a_gold_field():
    for path in _sources():
        text = path.read_text(encoding='utf-8')
        for name in GOLD_FIELDS:
            assert name not in text, f'{path.name} mentions {name}'


def test_package_never_reads_ambiguous_gold_keys():
    for path in _sources():
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and node.slice.value in AMBIGUOUS:
                assert isinstance(node.ctx, ast.Store) or path.name in ('batch.py',), f'{path.name}:{node.lineno}'
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'get'
                    and node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value in AMBIGUOUS):
                raise AssertionError(f'{path.name}:{node.lineno} reads {node.args[0].value!r}')


def test_package_does_not_import_eval_code():
    for path in _sources():
        text = path.read_text(encoding='utf-8')
        for banned in ('rag_metrics', 'evidence_metrics', 'evaluate_dev', '_evalkit', 'dev.jsonl', 'test.jsonl'):
            assert banned not in text, f'{path.name} mentions {banned}'


def test_only_one_module_opens_question_files():
    for path in _sources():
        if path.name == 'qio.py':
            continue
        assert 'read_questions' not in path.read_text(encoding='utf-8') or path.name == 'cli.py'


def test_reader_drops_gold_fields(tmp_path):
    row = {'query_id': 'Q1', 'question': 'What?', 'gold_answer': '42', 'evidence': [{'doc_id': 'D', 'page': 1}],
           'should_abstain': False, 'category': 'single_hop', 'unit': 'USD'}
    p = tmp_path / 'q.jsonl'
    p.write_text(json.dumps(row) + '\n', encoding='utf-8')
    assert read_questions(p) == [('Q1', 'What?')]


@pytest.mark.corpus
def test_dev_predictions_do_not_depend_on_gold_fields(real, tmp_path):
    full = ROOT / 'data' / 'dev.jsonl'
    stripped = tmp_path / 'dev_stripped.jsonl'
    with open(full, encoding='utf-8') as f, open(stripped, 'w', encoding='utf-8') as out:
        for line in f:
            if line.strip():
                o = json.loads(line)
                out.write(json.dumps({'query_id': o['query_id'], 'question': o['question']}) + '\n')
    a, _, _, _ = run_batch(real['pipe'], read_questions(full), workers=4)
    b, _, _, _ = run_batch(real['pipe'], read_questions(stripped), workers=4)
    strip = lambda r: {k: v for k, v in r.items() if k != 'latency_ms'}          # noqa: E731
    assert [strip(r) for r in a] == [strip(r) for r in b]


def test_no_question_id_or_document_id_literal_in_code():
    """no rule may be keyed on a question, a document or a company: string literals in the code (docstrings aside)
    must not contain a query id or a corpus document id"""
    import re
    pat = re.compile(r'Q_(?:DEV|TEST)_\d+|FIN_\d{4}')
    for path in _sources():
        tree = ast.parse(path.read_text(encoding='utf-8'))
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    docstrings.add(id(first.value))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                assert not pat.search(node.value), f'{path.name}:{node.lineno} has an id literal'
