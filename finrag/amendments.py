"""10-K/A amendments and Form 8-K Item 4.02 notices -> restated cells.

Each amendment page carries a block "Line item | Fiscal period | As restated" and a note sentence for each row:
    (1) "Cost of sales" for fiscal 2019 has been restated to 18,409.
The table row gives the value and the box (gold boxes sit on the table row). The note gives the full line item,
because a long label wraps inside the table. If a document has notes but no parsable table rows, the note's own
number is used as the box, so a new layout degrades to a usable answer instead of a silent miss.
"""
from __future__ import annotations

import re

from .pdf_parse import YEAR_TOK, parse_number, visual_rows
from .textnorm import clean, squash

_ROW = re.compile(r'^(.*?)\s+(?:Fiscal|FY|fiscal)\s*((?:19|20)\d{2})\s+(\S+)$')
# the label is delimited by straight quotes; curly quotes may occur inside it ("Available-for-sale (“AFS”) ...")
_NOTE = re.compile(r'"([^"]+)"\s*for\s*fiscal\s*(?:year\s*)?((?:19|20)\d{2})\s*(?:has|have)\s*been\s*(?:restated|revised|corrected)\s*to\s*'
                   r'(\(?-?\$?\s?[\d,]*\.?\d+\)?)', re.I)


def parse_amendment(pages_words):
    """[(label, fiscal_year, value, page, bbox)] for every restated cell in an amendment document"""
    out = []
    for page_no, words in enumerate(pages_words, start=1):
        vr = visual_rows(words)
        table = []
        for y0, y1, ws in vr:
            text = clean(' '.join(w[4] for w in ws))
            m = _ROW.match(text)
            if m and parse_number(ws[-1][4]) is not None and not YEAR_TOK.match(ws[-1][4]):
                table.append((m.group(1).strip(), int(m.group(2)), parse_number(ws[-1][4])[0], tuple(ws[-1][:4])))
        flat = [w for y0, y1, ws in vr for w in ws]
        text = ' '.join(w[4] for w in flat)          # raw text: straight and curly quotes must stay distinct here
        notes = []
        for m in _NOTE.finditer(text):
            pn = parse_number(m.group(3).replace(' ', '').rstrip('.'))
            if pn is not None:
                notes.append((m.group(1).strip(), int(m.group(2)), pn[0], m.end(3)))
        used = set()
        for lab, fy, val, bbox in table:
            full = lab
            for i, (nlab, nfy, nval, _) in enumerate(notes):
                if i not in used and nfy == fy and abs(nval - val) < 1e-9 and squash(nlab).startswith(squash(lab)):
                    full = nlab                      # the note has the whole label; the table row may hold its first line
                    used.add(i)
                    break
            out.append((full, fy, val, page_no, bbox))
        for i, (nlab, nfy, nval, end) in enumerate(notes):
            if i in used:
                continue
            box = _word_box_at(flat, text, end)      # a note with no table row: box the number in the note
            if box is not None:
                out.append((nlab, nfy, nval, page_no, box))
    return out


def _word_box_at(flat, text, end_char):
    """box of the word that ends at character offset `end_char` of the joined page text"""
    pos = 0
    for w in flat:
        t = w[4]
        nxt = pos + len(t)
        if pos < end_char <= nxt + 1:
            return tuple(w[:4])
        pos = nxt + 1
    return None
