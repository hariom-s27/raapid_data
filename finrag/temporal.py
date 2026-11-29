"""Temporal resolution: the latest authoritative value for a (company, line item, fiscal year).

The overlay holds every restated cell from 10-K/A amendments and Item 4.02 notices. The key carries the restated
cell's own fiscal year, because an amendment to the fiscal 2019 report can restate fiscal 2017 (129 of the 228
restated cells in the corpus restate an earlier year than the amendment's own).

Authority is decided for each figure, not for each document:
  1. an entry is dropped only when an amendment that supersedes its amendment restates the same figure;
  2. then the latest filing_date wins;
  3. then the larger doc_id (a stable tie-break).
No text inside a document can switch the overlay off. Only the question can, by asking for the original amount.
"""
from __future__ import annotations

from dataclasses import dataclass

from .index import Index, company_key
from .textnorm import squash


@dataclass(slots=True)
class Restated:
    doc_id: str
    page: int
    label: str
    year: int
    value: float
    bbox: tuple
    filing_date: str
    supersedes: str | None


class Overlay:
    def __init__(self, index: Index):
        self.cells = {}                              # (company, squashed label, year) -> [Restated]
        meta = {d['doc_id']: d for d in index.corpus}
        for doc_id in sorted(index.docs):
            di = index.docs[doc_id]
            m = meta[doc_id]
            for label, fy, value, page, bbox in di.amend:
                key = (company_key(doc_id), squash(label), fy)
                self.cells.setdefault(key, []).append(
                    Restated(doc_id, page, label, fy, value, tuple(bbox), m['filing_date'], m.get('supersedes_doc_id')))

    def entries(self, company: str, label: str, year: int):
        return self.cells.get((company, squash(label), year), [])

    def latest(self, company: str, label: str, year: int):
        """the authoritative restated cell for this figure, or None"""
        es = self.entries(company, label, year)
        if not es:
            return None
        superseded = {e.supersedes for e in es if e.supersedes}          # amendments replaced for THIS figure
        live = [e for e in es if e.doc_id not in superseded] or es
        return max(live, key=lambda e: (e.filing_date, e.doc_id))

    def __len__(self):
        return len(self.cells)
