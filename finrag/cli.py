"""Command line: build the index, answer a file of questions, explain one answer, list the restatements.

    python -m finrag.cli run --input questions.jsonl --output preds.jsonl
    python -m finrag.cli build-index
    python -m finrag.cli explain --question "..."
    python -m finrag.cli audit-amendments
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .batch import run_batch
from .config import load_config, preset_names
from .index import IndexBuildError, build_index, ensure_index, index_status
from .pipeline import Pipeline
from .qio import read_questions, write_jsonl
from .telemetry import hardware, latency_summary, write_run_log

ROOT = Path(__file__).resolve().parent.parent


def _log(msg: str):
    print(f'[finrag] {msg}', file=sys.stderr, flush=True)


def _config(args):
    cfg = load_config(args.config, preset=args.preset, root=str(Path(args.config).resolve().parent))
    over = {}
    for item in args.set or []:
        k, _, v = item.partition('=')
        over[k] = json.loads(v) if v[:1] in '[{"-0123456789tfn' and v not in ('none',) else v
    if getattr(args, 'data_dir', None):
        over['data_dir'] = str(Path(args.data_dir).resolve())
    return cfg.with_overrides(**over) if over else cfg


def cmd_build(args):
    cfg = _config(args)
    if index_status(cfg.data_dir, cfg.artifacts_dir) == 'ok' and not args.force:
        _log('index is up to date (use --force to rebuild)')
        return 0
    meta = build_index(cfg.data_dir, cfg.artifacts_dir, workers=cfg.build_workers or None, log=_log)
    return 0


def cmd_run(args):
    cfg = _config(args)
    if not Path(args.input).exists() and not Path(args.input).is_absolute() and (ROOT / args.input).exists():
        args.input = str(ROOT / args.input)          # a path inside the repository also works when called from another folder
    if not Path(args.input).exists():
        _log(f'input file not found: {args.input}')
        return 2
    try:
        questions = read_questions(args.input)
    except ValueError as exc:
        _log(f'cannot read the question file: {exc}')
        return 2
    t0 = time.perf_counter()
    index = ensure_index(cfg.data_dir, cfg.artifacts_dir, workers=cfg.build_workers or None, log=_log)
    load_s = time.perf_counter() - t0
    pipe = Pipeline(index, cfg)
    workers = args.workers or cfg.concurrency
    _log(f'{len(questions)} questions, {workers} workers, preset {args.preset}, config {cfg.hash()}')
    rows, traces, stats, errors = run_batch(pipe, questions, workers=workers)
    write_jsonl(args.output, rows)
    summary = latency_summary([r['latency_ms'] for r in rows])
    log = {'finrag_version': __version__, 'input': str(args.input), 'output': str(args.output), 'preset': args.preset,
           'config_hash': cfg.hash(), 'config': {k: v for k, v in asdict(cfg).items() if not k.endswith('_dir')},
           'index': {k: index.meta.get(k) for k in ('index_sha256', 'index_build_time_s', 'n_docs', 'n_pages', 'n_rows',
                                                    'source_hash', 'build_workers')},
           'index_load_s': round(load_s, 3), 'batch': stats, 'latency': summary, 'hardware': hardware(),
           'tokens': {'prompt': 0, 'completion': 0}, 'cost_usd': 0.0,
           'cost_method': 'CPU only, no model and no API call: $0 compute under the brief', 'errors': errors,
           'hashseed': os.environ.get('PYTHONHASHSEED')}
    run_log = args.run_log or str(Path(cfg.logs_dir) / (Path(args.output).stem + '.run.json'))
    write_run_log(run_log, log)
    if args.traces:
        write_jsonl(args.traces, [{'query_id': qid, **traces[qid]} for qid, _ in questions])
    _log(f"wrote {args.output}: {stats['n']} rows, {stats['n_abstained']} abstentions, {stats['n_errors']} errors, "
         f"mean {summary['mean_latency_s'] * 1000:.2f} ms, p95 {summary['p95_latency_s'] * 1000:.2f} ms, "
         f"batch {stats['batch_wall_s']} s; run log {run_log}")
    return 0


def cmd_explain(args):
    cfg = _config(args)
    index = ensure_index(cfg.data_dir, cfg.artifacts_dir, workers=cfg.build_workers or None, log=_log)
    out, trace = Pipeline(index, cfg).answer(args.question)
    print(json.dumps({'prediction': out, 'trace': trace}, indent=2, ensure_ascii=False, default=str))
    return 0


def cmd_audit(args):
    """every restated figure, and whether a later filing overrides it"""
    cfg = _config(args)
    index = ensure_index(cfg.data_dir, cfg.artifacts_dir, workers=cfg.build_workers or None, log=_log)
    pipe = Pipeline(index, cfg)
    n = 0
    for (company, _, year), entries in sorted(pipe.overlay.cells.items()):
        best = pipe.overlay.latest(company, entries[0].label, year)
        for e in entries:
            n += 1
            print(json.dumps({'company': company, 'fiscal_year': year, 'label': e.label, 'value': e.value,
                              'doc_id': e.doc_id, 'page': e.page, 'filing_date': e.filing_date,
                              'supersedes': e.supersedes, 'authoritative': e is best}, ensure_ascii=False, default=str))
    _log(f'{n} restated figures')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='finrag', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--config', default=str(ROOT / 'config.yaml'))
    ap.add_argument('--preset', default='final', help='one of: ' + ', '.join(preset_names(ROOT / 'config.yaml')))
    ap.add_argument('--set', action='append', metavar='KEY=VALUE', help='override one config value')
    ap.add_argument('--data-dir', help='folder with corpus_index.jsonl and corpus/ (default: data/)')
    # the same options are accepted after the subcommand ("run --input x --output y --preset B5_abstention")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--config', default=argparse.SUPPRESS)
    common.add_argument('--preset', default=argparse.SUPPRESS)
    common.add_argument('--set', action='append', metavar='KEY=VALUE', default=argparse.SUPPRESS)
    common.add_argument('--data-dir', default=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build-index', parents=[common], help='parse the corpus once and store the index under artifacts/')
    b.add_argument('--force', action='store_true')
    b.set_defaults(fn=cmd_build)
    r = sub.add_parser('run', parents=[common], help='answer every question in a JSONL file')
    r.add_argument('--input', required=True)
    r.add_argument('--output', required=True)
    r.add_argument('--workers', type=int, default=0, help='default: concurrency in config.yaml (8)')
    r.add_argument('--run-log', help='default: logs/<output name>.run.json')
    r.add_argument('--traces', help='also write one trace per question to this JSONL file')
    r.set_defaults(fn=cmd_run)
    e = sub.add_parser('explain', parents=[common], help='answer one question and print the trace')
    e.add_argument('--question', required=True)
    e.set_defaults(fn=cmd_explain)
    a = sub.add_parser('audit-amendments', parents=[common], help='list every restated figure found in 10-K/A and restatement notices')
    a.set_defaults(fn=cmd_audit)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except IndexBuildError as exc:
        _log(str(exc))
        return 4


if __name__ == '__main__':
    sys.exit(main())
