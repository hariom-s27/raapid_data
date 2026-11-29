"""The command line on the synthetic corpus: output file, run log, traces, exit codes."""
import json
import os
import subprocess
import sys
from pathlib import Path

from finrag.schema import Prediction

ROOT = Path(__file__).resolve().parent.parent


def _run(args, **kw):
    env = dict(os.environ, PYTHONHASHSEED='0')
    return subprocess.run([sys.executable, '-m', 'finrag.cli', *args], cwd=ROOT, env=env, capture_output=True, text=True, **kw)


def test_run_writes_predictions_log_and_traces(tiny, tmp_path):
    qfile = tmp_path / 'q.jsonl'
    qs = [{'query_id': 'Q1', 'question': 'What was Acme Robotics\'s "Total revenue" for fiscal year 2021?', 'gold_answer': '1'},
          {'query_id': 'Q2', 'question': 'What was Acme Robotics\'s "Total revenue" for fiscal year 2035?'}]
    qfile.write_text(''.join(json.dumps(q) + '\n' for q in qs), encoding='utf-8')
    out, log, traces = tmp_path / 'preds.jsonl', tmp_path / 'run.json', tmp_path / 'traces.jsonl'
    common = ['--data-dir', str(tiny['data']), '--set', f'artifacts_dir={json.dumps(str(tiny["artifacts"]))}']
    res = _run([*common, 'run', '--input', str(qfile), '--output', str(out), '--run-log', str(log), '--traces', str(traces)])
    assert res.returncode == 0, res.stderr
    rows = [json.loads(line) for line in out.read_text(encoding='utf-8').splitlines()]
    assert [r['query_id'] for r in rows] == ['Q1', 'Q2']
    assert rows[0]['answer'] == '1500' and rows[1]['answer'] == 'INSUFFICIENT_EVIDENCE'
    for r in rows:
        Prediction(**r)
        assert set(r) == {'query_id', 'answer', 'abstained', 'citations', 'evidence', 'latency_ms', 'prompt_tokens',
                          'completion_tokens', 'estimated_cost_usd'}
    run = json.loads(log.read_text(encoding='utf-8'))
    assert run['batch']['workers'] == 8 and run['batch']['n'] == 2 and run['cost_usd'] == 0.0
    assert run['latency']['mean_latency_s'] > 0 and run['hardware']['cpu_cores'] >= 1
    assert len(traces.read_text(encoding='utf-8').splitlines()) == 2


def test_missing_input_is_a_clear_error(tiny, tmp_path):
    res = _run(['--data-dir', str(tiny['data']), 'run', '--input', str(tmp_path / 'nope.jsonl'), '--output', str(tmp_path / 'o.jsonl')])
    assert res.returncode == 2 and 'not found' in res.stderr


def test_explain_prints_a_trace(tiny):
    res = _run(['--data-dir', str(tiny['data']), '--set', f'artifacts_dir={json.dumps(str(tiny["artifacts"]))}',
                'explain', '--question', 'What was Acme Robotics\'s "Net income" for fiscal year 2020?'])
    assert res.returncode == 0, res.stderr
    obj = json.loads(res.stdout)
    assert obj['prediction']['answer'] == '140' and obj['trace']['operands'][0]['source'] == 'overlay'


def _questions(tmp_path):
    q = tmp_path / 'q.jsonl'
    q.write_text(json.dumps({'query_id': 'Q1', 'question': 'What was Acme Robotics\'s "Net income" for fiscal year 2020?'}) + '\n',
                 encoding='utf-8')
    return q


def test_run_eval_sh_from_another_folder_with_relative_paths_and_options(tiny, tmp_path):
    """audit findings 8 and 11: --preset after the file arguments was rejected, and relative paths resolved against
    the repository instead of the caller's folder"""
    import shutil
    import pytest
    if shutil.which('bash') is None:
        pytest.skip('bash not available')
    _questions(tmp_path)
    env = dict(os.environ, FINRAG_PYTHON=sys.executable)
    res = subprocess.run(['bash', str(ROOT / 'run_eval.sh'), '--input', 'q.jsonl', '--output', 'out.jsonl', '--preset', 'B4_overlay',
                          '--data-dir', str(tiny['data']), '--set', f'artifacts_dir={json.dumps(str(tiny["artifacts"]))}',
                          '--run-log', 'run.json'], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    row = json.loads((tmp_path / 'out.jsonl').read_text(encoding='utf-8'))
    assert row['answer'] == '140'
    assert json.loads((tmp_path / 'run.json').read_text(encoding='utf-8'))['preset'] == 'B4_overlay'


def test_bad_question_file_is_a_clear_error_not_a_traceback(tiny, tmp_path):
    bad = tmp_path / 'bad.jsonl'
    bad.write_text('{"query_id": "Q1", "question": "a"}\n{oops\n', encoding='utf-8')
    res = _run(['--data-dir', str(tiny['data']), 'run', '--input', str(bad), '--output', str(tmp_path / 'o.jsonl')])
    assert res.returncode == 2 and 'line 2' in res.stderr and 'Traceback' not in res.stderr
    assert not (tmp_path / 'o.jsonl').exists()


def test_missing_corpus_is_a_clear_error(tmp_path):
    data = tmp_path / 'data'
    data.mkdir()
    q = _questions(tmp_path)
    res = _run(['--data-dir', str(data), '--set', f'artifacts_dir={json.dumps(str(tmp_path / "art"))}', 'run', '--input', str(q),
                '--output', str(tmp_path / 'o.jsonl')])
    assert res.returncode == 4 and 'corpus_index.jsonl' in res.stderr and 'Traceback' not in res.stderr


def test_same_predictions_under_two_hash_seeds(tiny, tmp_path):
    qfile = tmp_path / 'q.jsonl'
    qs = ['What was Acme Robotics\'s "Net income" for fiscal year 2020?',
          'Acme Robotics, annual report (Form 10-K) for fiscal year 2021: What was the percentage change in net income from 2020 to 2021?',
          'Borealis Foods, annual report (Form 10-K) for fiscal year 2020: What was the ratio of the 2021 lease payments to 2023?',
          'What was Acme Robotics\'s Scope 3 greenhouse gas emissions in fiscal year 2020?']
    qfile.write_text(''.join(json.dumps({'query_id': f'Q{i}', 'question': q}) + '\n' for i, q in enumerate(qs)), encoding='utf-8')
    outs = []
    for seed in ('1', '31337'):
        out = tmp_path / f'p{seed}.jsonl'
        res = subprocess.run([sys.executable, '-m', 'finrag.cli', '--data-dir', str(tiny['data']), '--set',
                              f'artifacts_dir={json.dumps(str(tiny["artifacts"]))}', 'run', '--input', str(qfile), '--output', str(out),
                              '--run-log', str(tmp_path / f'r{seed}.json')], cwd=ROOT, env=dict(os.environ, PYTHONHASHSEED=seed),
                             capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        rows = [json.loads(line) for line in out.read_text(encoding='utf-8').splitlines()]
        for r in rows:
            r.pop('latency_ms')
        outs.append(rows)
    assert outs[0] == outs[1] and len(outs[0]) == 4
