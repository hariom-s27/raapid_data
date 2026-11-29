"""The naive baseline for the ablation table: BM25 page retrieval, then the first number on the best-matching line.

No model, no table logic, no abstention. It exists so the ladder has an honest bottom rung (B0, B1) and so the
switches below "free-form" have something to fall back to. BM25 is 40 lines of standard Okapi (k1 = 1.5, b = 0.75),
written here to avoid a dependency for a component the final system does not use.
"""
from __future__ import annotations

import math
import re
import threading

from .compute import Operand
from .index import Index, load_pages

_TOK = re.compile(r'[a-z0-9]+')


def _tok(s: str):
    return _TOK.findall(s.lower())


class Baseline:
    def __init__(self, index: Index, artifacts_dir, k1: float = 1.5, b: float = 0.75):
        self.index = index
        self.artifacts_dir = artifacts_dir
        self.k1, self.b = k1, b
        self._lock = threading.Lock()
        self._ready = False

    def _build(self):
        with self._lock:
            if self._ready:
                return
            pages = load_pages(self.artifacts_dir)
            self.keys, self.lens, post = [], [], {}
            for doc_id in sorted(pages):
                for pno, text in enumerate(pages[doc_id], start=1):
                    toks = _tok(text)
                    idx = len(self.keys)
                    self.keys.append((doc_id, pno))
                    self.lens.append(len(toks))
                    tf = {}
                    for t in toks:
                        tf[t] = tf.get(t, 0) + 1
                    for t, c in tf.items():
                        post.setdefault(t, []).append((idx, c))
            n = len(self.keys)
            self.avg = sum(self.lens) / max(1, n)
            self.post = post
            self.idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in post.items()}
            self.rows_by_page = {}
            for doc_id, di in self.index.docs.items():
                for i, r in enumerate(di.rows):
                    self.rows_by_page.setdefault((doc_id, r.page), []).append((False, i))
                for i, r in enumerate(di.inj_rows):
                    self.rows_by_page.setdefault((doc_id, r.page), []).append((True, i))
            self._ready = True

    def pages(self, question: str, doc_ids=None, top: int = 5):
        """[(score, doc_id, page)] best first, optionally restricted to some documents"""
        if not self._ready:
            self._build()
        scores = {}
        for t in set(_tok(question)):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for idx, c in self.post[t]:
                if doc_ids is not None and self.keys[idx][0] not in doc_ids:
                    continue
                denom = c + self.k1 * (1 - self.b + self.b * self.lens[idx] / self.avg)
                scores[idx] = scores.get(idx, 0.0) + idf * c * (self.k1 + 1) / denom
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], self.keys[kv[0]]))[:top]
        return [(s, *self.keys[i]) for i, s in ranked]

    def answer(self, question: str, doc_ids=None, use_inj: bool = True):
        """Operand for the first number on the line that shares most words with the question, on the top pages"""
        qt = set(_tok(question))
        for _, doc_id, pno in self.pages(question, doc_ids):
            di = self.index.docs[doc_id]
            best = None
            for inj, i in self.rows_by_page.get((doc_id, pno), []):
                if inj and not use_inj:
                    continue
                r = (di.inj_rows if inj else di.rows)[i]
                cells = [c for c in r.cells if c.value is not None and not c.is_year]
                if not cells:
                    continue
                ov = len(qt & set(_tok(r.full_label or r.text)))
                key = (ov, -r.y0)
                if best is None or key > best[0]:
                    best = (key, r, cells[0])
            if best is not None:
                _, r, c = best
                return Operand(c.value, doc_id, r.page, c.bbox, c.text, r.label, c.year, c.pct, None, 'baseline')
        return None
