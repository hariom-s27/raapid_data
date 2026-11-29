"""PDF words -> visual lines -> units -> rows with a label, numeric cells and a column year.

Why not a library table finder: on 60 gold pages this model put the quoted label and the gold value in one row for
152/152 operands at 7 ms a page; PyMuPDF find_tables got 130/152 at about 470 ms a page (docs/DECISIONS.md D03).

The model, in order:
  1. words on one baseline form a visual line;
  2. a visual line is split into units at column gutters, so prose from the other page column or a second table
     never ends up inside a row;
  3. inside a unit, everything after the last word is the numeric tail (the cells); the words before it are the label;
  4. a header line is a line whose only numbers are years; its cells are mapped to the row's cells by position when
     the header has no more cells than the row (merged headers), otherwise by x (docs/DECISIONS.md D03b);
  5. label-only lines directly above or below a row are kept as wrap context, because long labels wrap.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .textnorm import clean

MINUS = '–—−-'            # hyphen last, so it can never form a range inside a character class
NUM_CORE = re.compile(r'^[\(\[]?[+' + MINUS + r']?\$?\(?[+' + MINUS + r']?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)\)?%?[\)\]]?[\*†]?$')
YEAR_TOK = re.compile(r'^(?:FY|fy)?((?:19|20)\d{2})(?:[\*†]+|\(\w{1,2}\))?[:;,.]?$')
MONTHS = frozenset('''january february march april may june july august september october november december
jan feb mar apr jun jul aug sep sept oct nov dec'''.split())
LEADER = re.compile(r'^[.…_]{1,}$')
FOOTREF = re.compile(r'^\(?[a-z0-9]{1,2}\)$|^[\*†]+$')
FOOT_GLUED = re.compile(r'^\((?:\d{1,2}|[a-z])\)$')
EMPTY_CELL = frozenset(['—', '–', '-', '−', '--', '——', 'nm', 'n/a', 'na', 'n.m.', '—%', '-%'])
SYMS = frozenset(['$', '(', ')', '%', '$(', '($', '+'])
SCALE_WORDS = {'thousand': 1e3, 'thousands': 1e3, 'million': 1e6, 'millions': 1e6, 'billion': 1e9, 'billions': 1e9}


@dataclass(slots=True)
class Cell:
    text: str
    value: float | None            # None for an empty cell (a dash)
    x0: float
    y0: float
    x1: float
    y1: float
    is_year: bool = False
    pct: bool = False
    year: int | None = None        # fiscal year of the column, from the header
    col: str = ''                  # header words above the column

    @property
    def bbox(self):
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass(slots=True)
class Row:
    page: int                      # 1-based
    y0: float
    y1: float
    x0: float                      # where the label starts
    label: str                     # nearest run of words left of the numbers
    full_label: str                # every word left of the numbers
    cells: list
    text: str
    prev: tuple = ()               # label-only lines directly above (wrap candidates)
    nxt: tuple = ()                # label-only lines directly below
    ctx: str = ''                  # caption and heading words around the table
    inj: bool = False              # built from a line the guard flagged as an instruction
    hcells: list = field(default_factory=list)   # header line: [(x0, x1, year|None, text)], stub removed
    words: list = field(default_factory=list)    # transient: (x0, x1, text) of the line; dropped before indexing

    @property
    def is_header(self):
        return bool(self.hcells) and any(h[2] is not None for h in self.hcells)

    @property
    def is_data(self):
        return bool(self.cells) and not self.is_header


def parse_number(tok: str):
    """(value, is_percent) or None. Parentheses and a leading minus mean negative."""
    t = tok.strip().rstrip(',;:')
    m = NUM_CORE.match(t)
    if not m:
        return None
    try:
        v = float(m.group(1).replace(',', ''))
    except ValueError:
        return None
    lead = t.lstrip('($[+')
    neg = ('(' in t and ')' in t) or (lead[:1] != '' and lead[:1] in MINUS)
    return (-v if neg else v, '%' in t)


def visual_rows(words, ytol: float = 0.5):
    """[(y0, y1, [word, ...])] top to bottom; words on one baseline, left to right"""
    ws = sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows = []
    for w in ws:
        placed = False
        for r in reversed(rows[-8:]):
            ov = min(r[1], w[3]) - max(r[0], w[1])
            h = min(r[1] - r[0], w[3] - w[1])
            if h > 0 and ov / h >= ytol:
                r[2].append(w)
                placed = True
                break
        if not placed:
            rows.append([w[1], w[3], [w]])
    for r in rows:
        r[2].sort(key=lambda w: (w[0], w[1]))
        ys = sorted(w[1] for w in r[2])
        ye = sorted(w[3] for w in r[2])
        r[0], r[1] = ys[len(ys) // 2], ye[len(ye) // 2]          # median band: superscripts do not stretch it
    rows.sort(key=lambda r: (r[0], r[2][0][0]))
    return [(r[0], r[1], r[2]) for r in rows]


def classify(ws):
    """one type for each word: Y year, N number, D empty cell, S symbol, L leader dots, F footnote mark, W word"""
    types = []
    for i, w in enumerate(ws):
        t = w[4]
        low = t.lower().strip(',.')
        if t in SYMS:
            types.append('S')
        elif (i and FOOT_GLUED.match(t) and types[-1] in 'WYNF'
              and (w[0] - ws[i - 1][2]) < 0.6 * max(4.0, w[3] - w[1])):
            types.append('F')                       # "2008 (1)", "debt(A)(B)": a footnote mark, not minus one
        elif LEADER.match(t):
            types.append('L')
        elif low in EMPTY_CELL:
            types.append('D')
        elif YEAR_TOK.match(t):
            types.append('Y')
        elif parse_number(t) is not None:
            prev = ws[i - 1][4].lower().strip(',.') if i else ''
            nxt = ws[i + 1][4].lower().strip(',.') if i + 1 < len(ws) else ''
            v = parse_number(t)[0]
            if 1 <= abs(v) <= 31 and float(v).is_integer() and (prev in MONTHS or nxt in MONTHS) and '$' not in t and '%' not in t:
                types.append('W')                   # day of month: "December 31," / "30 September"
            else:
                types.append('N')
        elif FOOTREF.match(t):
            types.append('F')
        else:
            types.append('W')
    return types


def _gap(h: float) -> float:
    return max(10.0, 1.0 * h)


def split_units(ws, ty, h):
    """indices of each unit: [optional text run][numeric runs ...]. A text run after numbers starts a new unit."""
    gap = _gap(h)
    segs, cur = [], []
    for i, w in enumerate(ws):
        if cur:
            pw = ws[cur[-1]]
            if (w[0] - pw[2]) > gap and ty[cur[-1]] != 'L' and ty[i] != 'L':
                segs.append(cur)
                cur = []
        cur.append(i)
    if cur:
        segs.append(cur)
    units, unit = [], []
    for seg in segs:
        numeric_only = all(ty[i] in 'NYDSFL' for i in seg) and any(ty[i] in 'NYD' for i in seg)
        neutral = all(ty[i] in 'SFL' for i in seg)          # a lone "$", footnote mark or run of leader dots
        if numeric_only or neutral:
            unit.extend(seg)
        else:
            if unit:
                units.append(unit)
            unit = list(seg)
    if unit:
        units.append(unit)
    return units


def _runs(ws, gap):
    runs, cur = [], []
    for w in ws:
        if cur and (w[0] - cur[-1][2]) > gap and not LEADER.match(cur[-1][4]) and not LEADER.match(w[4]):
            runs.append(cur)
            cur = []
        cur.append(w)
    if cur:
        runs.append(cur)
    return runs


def clean_label(toks) -> str:
    s = ' '.join(t for t in toks if not LEADER.match(t))
    s = re.sub(r'(\s*\.){3,}\s*', ' ', s)
    return s.strip(' .:…')


def _header_cells(ws, ty, h):
    """header line -> [(x0, x1, year|None, text)]: runs of words separated by a column gap, the stub dropped"""
    segs, cur = [], []
    for w, t in zip(ws, ty):
        if t == 'F':
            continue
        if cur and (w[0] - cur[-1][0][2]) > _gap(h):
            segs.append(cur)
            cur = []
        cur.append((w, t))
    if cur:
        segs.append(cur)
    cells = []
    for k, seg in enumerate(segs):
        yrs = [int(YEAR_TOK.match(w[4]).group(1)) for w, t in seg if t == 'Y']
        if k == 0 and not yrs and len(segs) > 1:
            continue                                # stub: "In millions", "Year ended December 31,"
        last_y = max((i for i, (w, t) in enumerate(seg) if t == 'Y'), default=-1)
        if yrs and any(t == 'W' for w, t in seg[last_y + 1:]):
            yrs = []                                # words after the year: a sentence, not a header cell
        text = ' '.join(w[4] for w, t in seg)
        if len(yrs) > 1:                            # "2009 2008" set with a narrow gap: one cell for each year
            for w, t in seg:
                if t == 'Y':
                    cells.append((w[0], w[2], int(YEAR_TOK.match(w[4]).group(1)), w[4]))
            continue
        cells.append((seg[0][0][0], seg[-1][0][2], yrs[0] if yrs else None, text))
    return cells


def build_rows(words, page_no: int, inj: bool = False):
    """all rows of one page (data rows, header rows and text rows), in reading order"""
    out = []
    for y0, y1, ws_all in visual_rows(words):
        h = max(4.0, y1 - y0)
        ty_all = classify(ws_all)
        if 'Y' in ty_all and 'N' not in ty_all:
            units = [list(range(len(ws_all)))]          # header line: keep whole so its cells stay together
        else:
            units = split_units(ws_all, ty_all, h)
        for unit in units:
            ws = [ws_all[i] for i in unit]
            ty = [ty_all[i] for i in unit]
            for i, t in enumerate(ty):                  # a dash between two words belongs to the label
                if t == 'D' and any(x == 'W' for x in ty[i + 1:]):
                    ty[i] = 'W'
            last_w = max((i for i, t in enumerate(ty) if t == 'W'), default=-1)
            start = last_w + 1
            # a number glued to the label by a normal word space, with more numbers after it, stays in the label
            while (start < len(ws) and start > 0 and ty[start] in 'NY' and ty[start - 1] == 'W'
                   and (ws[start][0] - ws[start - 1][2]) < 0.45 * h and any(t in 'NY' for t in ty[start + 1:])
                   and '$' not in ws[start][4] and '%' not in ws[start][4] and ',' not in ws[start][4]):
                start += 1
            row = Row(page=page_no, y0=y0, y1=y1, x0=ws[0][0], label='', full_label='', cells=[],
                      text=' '.join(w[4] for w in ws), inj=inj, words=[(w[0], w[2], w[4]) for w in ws])
            tail_ty = ty[start:]
            if 'Y' in ty and 'N' not in ty:
                row.hcells = _header_cells(ws, ty, h)
            elif 'Y' in tail_ty and 'N' not in tail_ty and 'D' not in tail_ty:
                # a header glued to prose from the other page column: its cells are the trailing years
                row.hcells = [(w[0], w[2], int(YEAR_TOK.match(w[4]).group(1)), w[4]) for w, t in zip(ws[start:], tail_ty) if t == 'Y']
            cells, i = [], start
            while i < len(ws):
                w, t = ws[i], ty[i]
                if t == 'N':
                    v, pct = parse_number(w[4])
                    cells.append(Cell(w[4], v, w[0], w[1], w[2], w[3], pct=pct))
                elif t == 'Y':
                    cells.append(Cell(w[4], float(YEAR_TOK.match(w[4]).group(1)), w[0], w[1], w[2], w[3], is_year=True))
                elif t == 'D':
                    nx = ws[i + 1] if i + 1 < len(ws) else None
                    if nx is not None and ty[i + 1] == 'N' and (nx[0] - w[2]) < 0.7 * h and w[4] in ('-', '–', '−', '—'):
                        v, pct = parse_number(nx[4])            # detached minus sign: "- 25%"
                        cells.append(Cell(nx[4], -abs(v), nx[0], nx[1], nx[2], nx[3], pct=pct))
                        i += 1
                    else:
                        cells.append(Cell(w[4], None, w[0], w[1], w[2], w[3]))
                i += 1
            left = [w for w, t in zip(ws[:start], ty[:start]) if t != 'S']
            if not left and cells and cells[0].is_year and any(not c.is_year and c.value is not None for c in cells[1:]):
                yc = cells.pop(0)                       # a table with years down the side: "2014  $62.05  $47.50"
                row.label = row.full_label = str(int(yc.value))
                row.x0 = yc.x0
            elif left:
                runs = _runs(left, max(9.0, 0.9 * h))
                row.label = clean_label([w[4] for w in runs[-1]])
                row.full_label = clean_label([w[4] for w in left])
                row.x0 = runs[-1][0][0]
            row.cells = cells
            out.append(row)
    assign_years(out)
    wrap_context(out)
    table_context(out)
    return out


def _col_tol(hc):
    xs = sorted(c[1] for c in hc)
    pitch = min((b - a for a, b in zip(xs, xs[1:])), default=80.0)
    return min(30.0, 0.45 * pitch)


def _map_header(data, hc):
    """[(cell, header cell | None)] for one row under one header line"""
    m, n = len(hc), len(data)
    if m <= n:
        # no more header cells than numbers: k-th header cell with k-th number. This is how the data set reads merged
        # headers ("Year ended 2016" over three columns); checked on the 228 restated cells of the amendments.
        return [(c, hc[k] if k < m else None) for k, c in enumerate(data)]
    tol = _col_tol(hc)                               # more header cells than numbers (blank cells): go by x position
    out = []
    for c in data:
        cx = (c.x0 + c.x1) / 2
        d, k = min((min(abs(h1 - c.x1), abs((h0 + h1) / 2 - cx)), k) for k, (h0, h1, _, _) in enumerate(hc))
        out.append((c, hc[k] if d <= tol else None))
    return out


def assign_years(rows):
    """column year and header text for every data cell, from the nearest header line above that fits the row"""
    hdrs = [r for r in rows if r.is_header]
    for r in rows:
        if not r.is_data:
            continue
        data = [c for c in r.cells if not c.is_year]
        if not data:
            continue
        lo, hi = data[0].x0 - 12.0, data[-1].x1 + 12.0
        for hr in sorted((h for h in hdrs if h.y0 < r.y0), key=lambda h: -h.y0):
            hc = [c for c in hr.hcells if c[1] >= lo and c[0] <= hi]      # header cells that reach over the numbers
            if not any(c[2] is not None for c in hc):
                continue
            mapped = _map_header(data, hc)
            if any(h is not None and h[2] is not None for _, h in mapped):
                for c, h in mapped:
                    if h is not None:
                        c.year = h[2]
                        c.col = h[3] if h[2] is None else ''
                break


def _other_column(p: Row, r: Row) -> bool:
    """is unit p part of another page column than data row r?"""
    return p.x0 > r.cells[0].x0 or (p.x0 + 4 < r.x0 - 60)


def wrap_context(rows):
    """label-only lines directly above and below each data row; they may be the rest of a wrapped label"""
    for i, r in enumerate(rows):
        if not r.is_data:
            continue
        hh = max(6.0, r.y1 - r.y0)
        prev, y_top, j = [], r.y0, i - 1
        while j >= 0 and len(prev) < 3:
            p = rows[j]
            if p.y0 >= r.y0 - 1 or _other_column(p, r):
                j -= 1
                continue
            if p.cells or p.hcells or (y_top - p.y1) > 0.9 * hh:
                break
            prev.insert(0, p.text)
            y_top = p.y0
            j -= 1
        r.prev = tuple(prev)
        nxt, y_bot, j = [], r.y1, i + 1
        while j < len(rows) and len(nxt) < 2:
            p = rows[j]
            if p.y0 <= r.y0 + 1 or _other_column(p, r):
                j += 1
                continue
            if p.cells or p.hcells or (p.y0 - y_bot) > 0.9 * hh:
                break
            nxt.append(p.text)
            y_bot = p.y1
            j += 1
        r.nxt = tuple(nxt)


def table_context(rows):
    """caption words for each data row (lines just above its table, headings inside it) and header words over each
    cell that has no year header. Used only by the free-form matcher."""
    zone, section, in_table = [], '', False
    for i, r in enumerate(rows):
        if r.is_data:
            if not in_table:
                zone, j = [], i - 1
                top = r.y0
                while j >= 0 and len(zone) < 4:
                    p = rows[j]
                    if p.is_data or (top - p.y1) > 3.0 * max(6.0, r.y1 - r.y0):
                        break
                    if not (p.y0 >= r.y0 - 1):
                        zone.append(p)
                        top = p.y0
                    j -= 1
                section = ''
                in_table = True
            cap = ' '.join(p.text for p in reversed(zone) if len(p.text) < 220)
            r.ctx = (cap + ' ' + section).strip()
            for c in r.cells:
                if c.year is None and not c.col and not c.is_year:
                    over = [t for p in zone for (a, b, t) in p.words if (a + b) / 2 >= c.x0 - 14 and (a + b) / 2 <= c.x1 + 14]
                    if over:
                        c.col = ' '.join(over[:8])
        elif r.is_header:
            continue
        else:
            if in_table and len(r.text) < 60 and i + 1 < len(rows) and rows[i + 1].is_data:
                section = r.text                # a heading inside the table ("Revenues:")
            elif in_table and not (i + 1 < len(rows) and (rows[i + 1].is_data or rows[i + 1].y0 <= r.y0 + 1)):
                in_table = False


# ----------------------------------------------------------------------------------------------- prose numbers
@dataclass(slots=True)
class ProseValue:
    value: float
    pct: bool
    scale: float | None
    year: int | None
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def bbox(self):
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass(slots=True)
class ProseFact:
    page: int
    text: str
    values: list


_SENT_END = re.compile(r'[.!?]["\')\]]?$')


def prose_facts(words, page_no: int):
    """sentences that pair a list of amounts with a list of years ("$97 million, $148 million and $107 million in
    2016, 2015 and 2014, respectively"), or that put a year next to each amount ("$92.3 million in fiscal 2019")"""
    out, sent = [], []
    ordered = sorted(words, key=lambda w: (w[5], w[6], w[7]))

    def flush():
        if len(sent) >= 4:
            f = _sentence_fact(sent, page_no)
            if f is not None:
                out.append(f)
        sent.clear()

    prev_block = None
    for w in ordered:
        if prev_block is not None and w[5] != prev_block:
            flush()
        prev_block = w[5]
        sent.append(w)
        t = w[4]
        if _SENT_END.search(t) and parse_number(t.rstrip('.')) is None and len(t) > 2 and not t[:-1].isupper():
            flush()
    flush()
    return out


def _sentence_fact(ws, page_no):
    ty = classify(ws)
    vals, years = [], []
    for i, (w, t) in enumerate(zip(ws, ty)):
        if t == 'N':
            v, pct = parse_number(w[4])
            nxt = ws[i + 1][4].lower().strip('.,;)') if i + 1 < len(ws) else ''
            prev = ws[i - 1][4].lower().strip('.,;(') if i else ''
            if not ('$' in w[4] or prev == '$' or nxt in SCALE_WORDS or pct or ',' in w[4].rstrip(',;') or '.' in w[4].rstrip('.,;')):
                continue                             # bare small integers in prose are counts, notes, page numbers
            vals.append((i, ProseValue(v, pct, SCALE_WORDS.get(nxt), None, w[0], w[1], w[2], w[3], w[4])))
        elif t == 'Y':
            years.append((i, int(YEAR_TOK.match(w[4]).group(1))))
    if len(vals) < 2 or not years or len(vals) > 12:
        return None
    text = ' '.join(w[4] for w in ws)
    ylist = list(dict.fromkeys(y for _, y in years))
    if 'respectively' in text.lower() and len(ylist) >= 2 and len(vals) % len(ylist) == 0:
        for k, (_, pv) in enumerate(vals):
            pv.year = ylist[k % len(ylist)]
    else:
        for i, pv in vals:                            # nearest year after the amount, before the next amount
            nxt_val = min((j for j, _ in vals if j > i), default=len(ws))
            cand = [y for j, y in years if i < j < min(nxt_val, i + 7)]
            if cand:
                pv.year = cand[0]
        if sum(1 for _, pv in vals if pv.year is not None) < 2:
            return None
    return ProseFact(page_no, clean(text)[:400], [pv for _, pv in vals])
