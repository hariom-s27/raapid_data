"""Evidence boxes and citations.

A box is the PyMuPDF word box of the chosen cell, trimmed to the digits. Against the 736 dev gold boxes with RAAPID's
hit rule: plain word box 736/736 (mean IoU 0.939), trimmed 736/736 (mean IoU 0.991), padded 4 pt 595/736, whole row
0/736 (docs/DECISIONS.md D14). The box always comes from the cell that supplied the operand, never from a text search,
so a number printed twice cannot be boxed in the wrong place.
"""
from __future__ import annotations

_LEAD = '$([+'
_TRAIL = ')]%*†,;:.'


def trim_box(text: str, bbox, trim: bool = True):
    """word box with currency signs, parentheses and percent signs cut off by character share"""
    x0, y0, x1, y1 = (float(v) for v in bbox)
    n = len(text)
    if not trim or n < 2:
        return [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]
    lead = len(text) - len(text.lstrip(_LEAD))
    core = text.rstrip(_TRAIL)
    trail = len(text) - len(core)
    if lead + trail >= n:
        lead = trail = 0
    cw = (x1 - x0) / n
    return [round(x0 + lead * cw, 2), round(y0, 2), round(x1 - trail * cw, 2), round(y1, 2)]


def evidence_for(operands, trim: bool = True):
    """([{doc_id, page, bbox}], [doc_id, ...]) one box for each operand; citations are the documents of the boxes"""
    ev, cites = [], []
    for o in operands:
        ev.append({'doc_id': o.doc_id, 'page': int(o.page), 'bbox': trim_box(o.text, o.bbox, trim)})
        if o.doc_id not in cites:
            cites.append(o.doc_id)
    return ev, cites
