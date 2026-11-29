"""Build, store and load the corpus index.

One file holds, for every document: the data rows of the page model, the rows built from guard-flagged lines (kept
apart and never read by the default configuration), prose facts, and for amendments the restated cells. The index is
written atomically; `index_meta.json` beside it records a SHA-256 of the file, a hash of the parser sources, the
PyMuPDF version and the hash of corpus_index.jsonl. Any mismatch at load time forces a rebuild.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import pickle
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .amendments import parse_amendment
from .guard import flag_lines
from .pdf_parse import ProseFact, Row, build_rows, prose_facts
from .textnorm import squash, tokens

INDEX_FILE = 'index.pkl'
PAGES_FILE = 'pages.pkl'
META_FILE = 'index_meta.json'
_INDEX_SOURCES = ('pdf_parse.py', 'guard.py', 'amendments.py', 'textnorm.py', 'index.py')


@dataclass(slots=True)
class DocIndex:
    doc_id: str
    n_pages: int
    rows: list = field(default_factory=list)        # clean data rows, reading order
    inj_rows: list = field(default_factory=list)    # data rows built from flagged lines (guard-off ablations only)
    prose: list = field(default_factory=list)
    inj_lines: list = field(default_factory=list)   # [(page, (x0, y0, x1, y1))] every flagged line
    amend: list = field(default_factory=list)       # [(label, fiscal_year, value, page, bbox)]
    labels: dict = field(default_factory=dict)      # squashed label variant -> [(rank, row index)]
    inj_labels: dict = field(default_factory=dict)


@dataclass
class Index:
    meta: dict
    corpus: list                                    # rows of corpus_index.jsonl
    docs: dict                                      # doc_id -> DocIndex
    idf: dict                                       # token -> inverse document frequency over row labels
    n_labels: int


def company_key(doc_id: str) -> str:
    """the stable company key is the numeric block of the doc_id (FIN_0151_FY2009_10K -> 0151)"""
    parts = doc_id.split('_')
    return parts[1] if len(parts) > 1 else doc_id


def label_variants(r: Row):
    """{squashed variant: rank}. 3 = the row's own label; 2 = label joined with ALL wrap lines above or below;
    1 = joined with only some of them (a heading may sit directly above a table row)."""
    out = {}

    def put(text, rank):
        k = squash(text)
        if k and out.get(k, 0) < rank:
            out[k] = rank

    put(r.label, 3)
    put(r.full_label, 3)
    for base in dict.fromkeys((r.label, r.full_label)):
        if not base:
            continue
        for k in range(1, len(r.prev) + 1):
            put(' '.join(r.prev[-k:]) + ' ' + base, 2 if k == len(r.prev) else 1)
        for k in range(1, len(r.nxt) + 1):
            put(base + ' ' + ' '.join(r.nxt[:k]), 2 if k == len(r.nxt) else 1)
    return out


def _label_map(rows):
    m = {}
    for i, r in enumerate(rows):
        for k, rank in label_variants(r).items():
            m.setdefault(k, []).append((rank, i))
    return m


def _strip(r: Row) -> Row:
    r.words = []
    r.hcells = []
    return r


def parse_document(job):
    """worker: (doc entry, pdf path) -> (DocIndex | None, [page text], error | None). PyMuPDF is opened inside the
    worker because document objects cannot cross process boundaries and the library is not thread-safe."""
    entry, path = job
    doc_id = entry['doc_id']
    try:
        import pymupdf
        doc = pymupdf.open(path)
        di = DocIndex(doc_id=doc_id, n_pages=doc.page_count)
        page_texts, all_words = [], []
        for pno, page in enumerate(doc, start=1):
            words = [tuple(w) for w in page.get_text('words')]
            lines = []
            for b in page.get_text('dict')['blocks']:
                if b.get('type') != 0:
                    continue
                for ln in b['lines']:
                    text = ''.join(s['text'] for s in ln['spans'])
                    if not text.strip():
                        continue
                    s0 = ln['spans'][0]
                    lines.append((tuple(ln['bbox']), text, (s0['font'], round(s0['size'], 1), s0['color']), tuple(ln['dir'])))
            flagged = flag_lines([(b, t, st) for b, t, st, _ in lines])
            rotated = [b for b, t, st, d in lines if abs(d[0] - 1.0) > 1e-3 or abs(d[1]) > 1e-3]
            bad = [lines[i][0] for i in sorted(flagged)]
            for b in bad:
                di.inj_lines.append((pno, tuple(round(x, 2) for x in b)))

            def inside(w, boxes):
                cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
                return any(b[0] - 0.5 <= cx <= b[2] + 0.5 and b[1] - 0.5 <= cy <= b[3] + 0.5 for b in boxes)

            flat = [w for w in words if not inside(w, rotated)]
            clean_words = [w for w in flat if not inside(w, bad)]
            inj_words = [w for w in flat if inside(w, bad)]
            all_words.append(clean_words)
            di.rows.extend(_strip(r) for r in build_rows(clean_words, pno) if r.is_data)
            if inj_words:
                di.inj_rows.extend(_strip(r) for r in build_rows(inj_words, pno, inj=True) if r.cells)
            di.prose.extend(prose_facts(clean_words, pno))
            page_texts.append(' '.join(w[4] for w in flat))
        if entry.get('doc_type') != '10-K':
            di.amend = parse_amendment(all_words)
        di.labels = _label_map(di.rows)
        di.inj_labels = _label_map(di.inj_rows)
        return di, page_texts, None
    except Exception as ex:                          # unreadable or corrupt PDF: skip it, report it, keep building
        return None, [], f'{doc_id}: {type(ex).__name__}: {ex}'


def source_hash() -> str:
    h = hashlib.sha256()
    here = Path(__file__).resolve().parent
    for name in _INDEX_SOURCES:
        h.update(name.encode())
        h.update((here / name).read_bytes().replace(b'\r\n', b'\n'))
    try:
        import pymupdf
        h.update(str(pymupdf.VersionBind).encode())
    except Exception:
        h.update(b'no-pymupdf')
    return h.hexdigest()


def file_sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


class IndexBuildError(RuntimeError):
    """the corpus cannot be indexed (no corpus index, no PDFs, or most PDFs unreadable)"""


def corpus_fingerprint(data_dir, corpus) -> str:
    """hash of every listed PDF's presence and size: cheap to recompute, changes when a file appears or is replaced"""
    h = hashlib.sha256()
    for e in corpus:
        p = Path(data_dir) / e['file']
        h.update(f"{e['file']}:{p.stat().st_size if p.exists() else 'missing'};".encode())
    return h.hexdigest()


def read_corpus_index(data_dir) -> list:
    path = Path(data_dir) / 'corpus_index.jsonl'
    if not path.exists():
        raise IndexBuildError(f'{path} not found: put the data folder (corpus/ and corpus_index.jsonl) there, or pass --data-dir')
    with open(path, encoding='utf-8') as f:
        rows = [json.loads(ln) for ln in f if ln.strip()]
    return sorted(rows, key=lambda d: d['doc_id'])


def build_index(data_dir, out_dir, workers: int | None = None, log=print) -> dict:
    """parse every PDF and write the index. Returns the meta dict."""
    t0 = time.time()
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    corpus = read_corpus_index(data_dir)
    jobs = [(e, str(data_dir / e['file'])) for e in corpus]
    workers = workers if workers is not None else max(1, min(4, os.cpu_count() or 1))
    results = {}
    skipped = []
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for (entry, _), res in zip(jobs, pool.map(parse_document, jobs, chunksize=8)):
                results[entry['doc_id']] = res
    else:
        for job in jobs:
            results[job[0]['doc_id']] = parse_document(job)
    docs, pages = {}, {}
    for entry in corpus:                             # fixed order: the file is identical whatever order the work ran in
        # One pickle round trip per document, in the parent. Which strings share an object depends on whether a
        # document was parsed here or came back from a worker; this makes the stored bytes the same either way
        # (tests/test_pipeline_synthetic.py::test_index_digest_does_not_depend_on_workers).
        di, texts, err = pickle.loads(pickle.dumps(results[entry['doc_id']], protocol=4))
        if err:
            skipped.append(err)
            continue
        docs[entry['doc_id']] = di
        pages[entry['doc_id']] = texts
    if not docs or len(skipped) > len(corpus) / 2:
        raise IndexBuildError(f'{len(skipped)} of {len(corpus)} PDFs could not be read under {data_dir}. Is the corpus folder '
                              f'there? First problem: {skipped[0] if skipped else "none"}')
    df, n = {}, 0
    for doc_id in sorted(docs):
        for r in docs[doc_id].rows:
            n += 1
            for t in set(tokens(r.label)):
                df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1 + n / (1 + c)) for t, c in sorted(df.items())}
    meta = {
        'finrag_version': __version__,
        'source_hash': source_hash(),
        'corpus_index_sha256': file_sha256(data_dir / 'corpus_index.jsonl'),
        'corpus_files_sha256': corpus_fingerprint(data_dir, corpus),
        'n_docs': len(docs), 'n_pages': sum(d.n_pages for d in docs.values()),
        'n_rows': sum(len(d.rows) for d in docs.values()),
        'n_prose_facts': sum(len(d.prose) for d in docs.values()),
        'n_restated_cells': sum(len(d.amend) for d in docs.values()),
        'n_flagged_lines': sum(len(d.inj_lines) for d in docs.values()),
        'n_flagged_pages': len({(k, p) for k, d in docs.items() for p, _ in d.inj_lines}),
        'skipped_files': skipped,
        'python': sys.version.split()[0],
    }
    payload = {'meta': dict(meta), 'corpus': corpus, 'docs': docs, 'idf': idf, 'n_labels': n}
    _atomic_pickle(payload, out_dir / INDEX_FILE)
    _atomic_pickle(pages, out_dir / PAGES_FILE)
    meta['index_sha256'] = file_sha256(out_dir / INDEX_FILE)
    meta['index_bytes'] = (out_dir / INDEX_FILE).stat().st_size
    meta['index_build_time_s'] = round(time.time() - t0, 2)
    meta['build_workers'] = workers
    tmp = out_dir / (META_FILE + '.tmp')
    tmp.write_text(json.dumps(meta, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    os.replace(tmp, out_dir / META_FILE)
    log(f"index built: {meta['n_docs']} documents, {meta['n_pages']} pages, {meta['n_rows']} rows, "
        f"{meta['n_restated_cells']} restated cells, {meta['n_flagged_lines']} flagged lines, "
        f"{len(skipped)} skipped, {meta['index_build_time_s']} s")
    return meta


def _atomic_pickle(obj, path: Path):
    tmp = path.with_suffix(path.suffix + '.tmp')
    with open(tmp, 'wb') as f:
        pickle.dump(obj, f, protocol=4)
    os.replace(tmp, path)


def index_status(data_dir, out_dir) -> str:
    """'ok', or the reason the stored index cannot be used"""
    out_dir = Path(out_dir)
    mpath, ipath = out_dir / META_FILE, out_dir / INDEX_FILE
    if not mpath.exists() or not ipath.exists():
        return 'missing'
    if not (out_dir / PAGES_FILE).exists():
        return 'page store missing'
    try:
        meta = json.loads(mpath.read_text(encoding='utf-8'))
    except Exception:
        return 'unreadable meta'
    if meta.get('source_hash') != source_hash():
        return 'parser sources changed'
    if meta.get('corpus_index_sha256') != file_sha256(Path(data_dir) / 'corpus_index.jsonl'):
        return 'corpus index changed'
    if meta.get('corpus_files_sha256') != corpus_fingerprint(data_dir, read_corpus_index(data_dir)):
        return 'corpus files changed'
    if meta.get('index_sha256') != file_sha256(ipath):
        return 'index file does not match its recorded checksum'
    return 'ok'


def load_index(out_dir) -> Index:
    out_dir = Path(out_dir)
    meta = json.loads((out_dir / META_FILE).read_text(encoding='utf-8'))
    with open(out_dir / INDEX_FILE, 'rb') as f:
        p = pickle.load(f)
    return Index(meta=meta, corpus=p['corpus'], docs=p['docs'], idf=p['idf'], n_labels=p['n_labels'])


def load_pages(out_dir) -> dict:
    with open(Path(out_dir) / PAGES_FILE, 'rb') as f:
        return pickle.load(f)


def ensure_index(data_dir, out_dir, workers: int | None = None, log=print) -> Index:
    status = index_status(data_dir, out_dir)
    if status != 'ok':
        log(f'index {status}: building it now (one-off, a few minutes on CPU)')
        build_index(data_dir, out_dir, workers=workers, log=log)
    return load_index(out_dir)
