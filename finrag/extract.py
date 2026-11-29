"""Operand extraction for a named line item: (filing, label, fiscal year) -> cell.

The label match is exact after normalisation (case, punctuation, spacing, hyphen breaks, trailing footnote marks).
Rank 3 = the row's own label; 2 = the label wrapped over all the label-only lines above or below; 1 = wrapped over
some of them. Only rows of the best rank are used. No fuzzy matching: a near-miss label is how an entity-mismatch
question differs from an answerable one (the fuzzy variant is ablation row X1).
"""
from __future__ import annotations

from dataclasses import dataclass

from .index import DocIndex
from .textnorm import squash, tokens


@dataclass(slots=True)
class Hit:
    doc_id: str
    page: int
    row_index: int
    label: str
    year: int | None
    value: float
    pct: bool
    bbox: tuple
    text: str
    rank: int
    inj: bool = False


def _rows_for(di: DocIndex, label: str, use_inj: bool, fuzzy: float | None):
    key = squash(label)
    found = [(rank, i, False) for rank, i in di.labels.get(key, [])]
    if use_inj:
        found += [(rank, i, True) for rank, i in di.inj_labels.get(key, [])]
    if not found and fuzzy:
        want = set(tokens(label, keep_stop=True))
        if want:
            for k, lst in di.labels.items():
                r = di.rows[lst[0][1]]
                have = set(tokens(r.label, keep_stop=True))
                if have and len(want & have) / len(want | have) >= fuzzy:
                    found += [(0, i, False) for _, i in lst]
    return found


def label_present(di: DocIndex, label: str, use_inj: bool = False, fuzzy: float | None = None) -> bool:
    return bool(_rows_for(di, label, use_inj, fuzzy))


def find_cells(di: DocIndex, label: str, year: int, use_inj: bool = False, fuzzy: float | None = None):
    """[Hit] for the line item in the column of `year`, best label rank only, reading order"""
    found = _rows_for(di, label, use_inj, fuzzy)
    out = []
    for rank, i, inj in found:
        r = (di.inj_rows if inj else di.rows)[i]
        for c in r.cells:
            if c.year == year and c.value is not None and not c.is_year:
                out.append(Hit(di.doc_id, r.page, i, r.label, year, c.value, c.pct, c.bbox, c.text, rank, inj))
    if not out:
        return []
    best = max(h.rank for h in out)
    out = [h for h in out if h.rank == best]
    out.sort(key=lambda h: (h.page, h.bbox[1], h.bbox[0]))
    return out
