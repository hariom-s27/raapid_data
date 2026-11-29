"""Free-form questions (no line item named): propose a small program, then execute it.

    propose:  operation (keywords) + operand cells (lexical match of the question against row labels, table captions,
              column headers and "respectively" sentences of the routed filing)
    execute:  arithmetic in compute.py conventions; the pipeline adds the overlay, the boxes and the citations

This is rules, not a model. It was developed on dev-tune only. The proposer is deliberately separate from the executor:
a model that returns "operation + operand cells" could replace `FreeformSolver.propose` and nothing else would change
(tests/test_freeform_contract.py drives the executor with a mock proposer).
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field

from .compute import Operand, Undefined, apply_op, same_scale
from .index import Index
from .textnorm import clean, tokens, years_in

PCT = r'(?:percent|percentage|percentual|%)\w*'
CHG = (r'(?:change|changed|increase|increased|decrease|decreased|decline|declined|growth|grew|grow|rise|rose|drop|dropped|'
       r'reduction|improvement|fluctuation)')


@dataclass
class Program:
    op: str                                  # pct_change | pct_of | ratio | diff | sum | avg | lookup
    operands: list
    score: float = 0.0                       # ranking score among candidates
    support: float = 0.0                     # share of the question's content words found in the matched rows
    note: str = ''
    formula: str = field(default='')


FORMULA = {'pct_change': '(new-old)/|old|*100', 'pct_of': '|part|/|whole|*100', 'ratio': '|a|/|b|', 'diff': 'a-b',
           'sum': 'sum', 'avg': 'mean', 'lookup': 'printed value'}


def execute(p: Program) -> float:
    """value of a program; the arithmetic itself lives in compute.py"""
    return apply_op(p.op, same_scale(p.operands))


# ----------------------------------------------------------------------------------------------- question analysis
def classify_op(q: str) -> str:
    low = clean(q).lower()
    if re.search(r'\bratio of\b|\bratio between\b|how many times', low):
        return 'ratio'
    if re.search(r'how many (?:percentage|basis) points', low):
        return 'diff'
    if (re.search(PCT + r'\W+(?:\w+\W+){0,3}?' + CHG, low) or re.search(CHG + r'\W+(?:\w+\W+){0,2}?' + PCT, low)
            or re.search(r'growth rate|rate of growth|rate of change|\broi\b|return on investment|by what ' + PCT
                         + r'|what ' + PCT + r' (?:did|has|have)', low)):
        if not re.search(r'(?:what|which) ' + PCT + r' of', low):
            return 'pct_change'
    if (re.search(r'(?:what|which) (?:' + PCT + r'|portion|fraction|proportion|share|part) of', low)
            or re.search(r'as a (?:' + PCT + r'|portion|part|share|fraction) of', low)
            or re.search(r'is what ' + PCT, low) or re.search(PCT + r' of (?:the )?total', low)
            or re.search(r'what (?:was|is|were) the ' + PCT + r' of', low)
            or re.search(r'how much of|\bmargin\b|make up|made up', low)
            or re.search(r'what ' + PCT + r' (?:does|do|is|are|was|were)', low)):
        return 'pct_of'
    if re.search(r'\baverage\b', low) and len(set(years_in(low))) >= 2 and not re.search(r'average (?:price|cost|rate)', low):
        return 'avg'
    if re.search(r'\b(?:total|sum|combined|aggregate)\b', low) and re.search(r'\bboth\b|\bcombined\b|through|\bsum\b', low):
        return 'sum'
    if re.search(r'change in|net change|difference|exceed|\brange\b|\bspread\b|net increase|net decrease|'
                 r'how much (?:more|higher|lower|greater|less)|variation', low):
        return 'diff'
    if re.search(CHG, low):
        return 'pct_change'
    return 'lookup'


def split_part_whole(low: str):
    """(part phrase, whole phrase) for percent-of and ratio questions, or None"""
    pctw = r'(?:percent|percentage|portion|fraction|proportion|share|part)\w*'
    verbs = r'(?:is|are|was|were|will be|will|has been|have been|did|does|do)'
    pats = [
        r'ratio of (?:the )?(?P<A>.+?) (?:to|compared with|compared to|versus|vs\.?|and) (?:the )?(?P<B>.+)$',
        r'(?P<A>.+?) (?:is|was|were|are) what ' + pctw + r' of (?:the )?(?P<B>.+)$',
        r'(?P<A>.+?) as a ' + pctw + r' of (?:the )?(?P<B>.+)$',
        r'(?:what|which) ' + pctw + r' of (?:the )?(?P<B>.+?) ' + verbs + r' (?P<A>.+)$',
        r'what (?:was|is|were) the ' + pctw + r' of (?:the )?(?P<A>.+?) (?:as a part of|as part of|compared to|compared with|relative to|among|to|in) (?:the )?(?P<B>.+)$',
        r'what ' + pctw + r' (?:does|do|did) (?P<A>.+?) (?:make up|represent|account for|comprise) (?:of )?(?:the )?(?P<B>.+)$',
    ]
    for pat in pats:
        m = re.search(pat, low)
        if m:
            a = re.sub(r'^(?:what (?:was|is|were) |in \d{4} what (?:was|is) |the )', '', m.group('A')).strip(' ?.')
            a = re.sub(r'^(?:due to|related to|attributable to|from|for|dedicated for|reported under|held by|under|projected to be|made up of) ', '', a)
            return a, m.group('B').strip(' ?.')
    return None


# ----------------------------------------------------------------------------------------------- facts
@dataclass(slots=True)
class RowFact:
    doc_id: str
    idx: int
    inj: bool
    page: int
    y0: float
    label: str
    lt: frozenset
    ct: frozenset
    cells: list                 # data cells (value present, not a year token)
    lyears: tuple               # years written in the label
    total: bool
    begin: bool
    end: bool
    after: bool                 # "Thereafter" row of a maturity table


def _row_fact(doc_id, i, r, inj=False) -> RowFact:
    label = r.label
    lt = set(tokens(label))
    ct = set(tokens(r.ctx))
    if r.prev:
        (lt if label[:1].islower() or not label else ct).update(tokens(' '.join(r.prev[-2:])))
    for c in r.cells:
        if c.col:
            ct.update(tokens(c.col))
    low = clean(label).lower()
    return RowFact(doc_id, i, inj, r.page, r.y0, label, frozenset(lt), frozenset(ct),
                   [c for c in r.cells if c.value is not None and not c.is_year],
                   tuple(years_in(label)), low.startswith('total') or low in ('total', 'totals'),
                   bool(re.search(r'beginning|january 1\b|start of', low)), bool(re.search(r'\bend\b|ending|december 31\b|close of', low)),
                   low.startswith(('thereafter', 'later years', 'after ')))


def _operand(rf: RowFact, c) -> Operand:
    return Operand(c.value, rf.doc_id, rf.page, c.bbox, c.text, rf.label, c.year, c.pct, None, 'cell')


class FreeformSolver:
    def __init__(self, index: Index, router):
        self.index, self.router = index, router
        self.idf_map = index.idf
        self.idf_default = max(index.idf.values()) if index.idf else 1.0
        self._facts = {}
        self._lock = threading.Lock()

    # -- shared pieces -------------------------------------------------------------------------------
    def idf(self, t: str) -> float:
        return self.idf_map.get(t, self.idf_default)

    def facts(self, doc_id: str, use_inj: bool):
        key = (doc_id, use_inj)
        f = self._facts.get(key)
        if f is None:
            di = self.index.docs[doc_id]
            f = [_row_fact(doc_id, i, r) for i, r in enumerate(di.rows)]
            if use_inj:
                f += [_row_fact(doc_id, i, r, True) for i, r in enumerate(di.inj_rows)]
            with self._lock:
                if len(self._facts) > 400:
                    self._facts.clear()
                self._facts[key] = f
        return f

    def sim(self, qt, rf: RowFact, extra=frozenset()):
        """(score, support): how much of the question the row covers, and how tight the row label is"""
        if not qt or not rf.lt:
            return 0.0, 0.0
        tot = sum(self.idf(t) for t in qt)
        cov = sum(self.idf(t) * (1.0 if t in rf.lt else (0.7 if t in extra else (0.5 if t in rf.ct else 0.0))) for t in qt)
        qs = set(qt)
        prec = sum(self.idf(t) for t in rf.lt if t in qs) / max(1e-9, sum(self.idf(t) for t in rf.lt))
        return 0.75 * cov / tot + 0.25 * prec, cov / tot

    def docs_for(self, q):
        """filings that can hold the evidence for a free-form question, or [] when none exists"""
        out = []
        for c in q.companies:
            wanted = list(dict.fromkeys(q.filing_years + [y for y in q.years if y not in q.filing_years]))
            if q.kind == 'prefixed':
                d = self.router.filing(c, q.filing_years[0])
                if d:
                    out.append(d['doc_id'])
                continue
            if wanted:
                for y in wanted:
                    d = self.router.filing(c, y)
                    if d and d['doc_id'] not in out:
                        out.append(d['doc_id'])
            else:
                out += [d['doc_id'] for d in self.router.filings(c)[:3]]
        return out

    # -- proposer ------------------------------------------------------------------------------------
    def propose(self, q, use_inj: bool = False):
        doc_ids = self.docs_for(q)
        if not doc_ids:
            return None
        body = q.body.split('?')[0] if '?' in q.body else q.body
        low = clean(body).lower()
        op = classify_op(body)
        years = list(dict.fromkeys(years_in(body)))
        qt = tokens(body, keep_ops=False)
        facts = [f for d in doc_ids for f in self.facts(d, use_inj)]
        if not facts or not qt:
            return None
        ranked = self._rank(facts, qt, 14)
        cands = []
        if op in ('pct_change', 'diff', 'avg', 'sum'):
            cands += self._row_years(ranked, op, years)
            cands += self._dated_rows(facts, qt, op, years, low)
            cands += self._rollforward(facts, qt, op, years, low)
            cands += self._prose(doc_ids, qt, op, years)
        if op in ('pct_change', 'diff', 'ratio', 'sum', 'avg'):
            cands += self._year_rows(facts, qt, op, years)
        if op in ('pct_of', 'ratio'):
            cands += self._part_whole(facts, low, op, years)
            cands += self._part_total(facts, ranked, qt, op, years)
        if op == 'lookup' or not cands:
            cands += self._lookup(ranked, years, op)
        if not cands:
            return None
        cands.sort(key=lambda c: (-c.score, c.operands[0].doc_id, c.operands[0].page, c.operands[0].bbox[1], c.operands[0].bbox[0]))
        best = cands[0]
        best.formula = FORMULA.get(best.op, '')
        return best

    def _rank(self, facts, qt, topn):
        scored = []
        for rf in facts:
            if not rf.cells:
                continue
            s, sup = self.sim(qt, rf)
            if s > 0:
                scored.append((s, sup, rf))
        scored.sort(key=lambda x: (-x[0], x[2].doc_id, x[2].page, x[2].y0))
        return scored[:topn]

    # one row, two (or more) year columns
    def _row_years(self, ranked, op, years):
        out = []
        ys = sorted(years)
        if len(ys) == 1 and op in ('pct_change', 'diff'):
            ys = [ys[0] - 1, ys[0]]
        if len(ys) < 2:
            return out
        for s, sup, rf in ranked:
            by_year = {}
            for c in rf.cells:
                if c.year is not None and c.year not in by_year:
                    by_year[c.year] = c
            if ys[0] in by_year and ys[-1] in by_year:
                if op in ('sum', 'avg'):
                    sel = [by_year[y] for y in ys if y in by_year]
                    if op == 'sum' and len(ys) == 2 and ys[1] - ys[0] > 1:      # "2014 through 2016"
                        sel = [by_year[y] for y in range(ys[0], ys[1] + 1) if y in by_year]
                    out.append(Program(op, [_operand(rf, c) for c in sel], s + 0.15, sup, 'one row, year columns'))
                else:
                    out.append(Program(op, [_operand(rf, by_year[ys[-1]]), _operand(rf, by_year[ys[0]])], s + 0.15, sup,
                                       'one row, two year columns'))
        return out

    # rows whose labels carry the dates ("Balance at December 31, 2012" / "... 2011")
    def _dated_rows(self, facts, qt, op, years, low):
        out = []
        ys = sorted(years)
        if not ys:
            return out
        if len(ys) == 1:
            same = [f for f in facts if ys[0] in f.lyears and f.cells]
            beg = [f for f in same if f.begin and not f.end]
            end = [f for f in same if f.end and not f.begin]
            pairs = [(e, b) for e in end for b in beg if e.page == b.page and e.doc_id == b.doc_id]
            prev = [f for f in facts if (ys[0] - 1) in f.lyears and f.cells]
            pairs += [(e, b) for e in same for b in prev if e.page == b.page and e.doc_id == b.doc_id and e.idx != b.idx
                      and (e.lt - b.lt == set() or len(e.lt & b.lt) >= max(1, len(e.lt) - 1))]
        else:
            new = [f for f in facts if ys[-1] in f.lyears and f.cells]
            old = [f for f in facts if ys[0] in f.lyears and f.cells]
            want_begin = bool(re.search(r'beginning of|start of', low))
            pairs = []
            for e in new:
                for b in old:
                    if e.page != b.page or e.doc_id != b.doc_id or e.idx == b.idx:
                        continue
                    if want_begin and not b.begin and any(x.begin for x in old if x.page == b.page):
                        continue
                    pairs.append((e, b))
        for e, b in pairs:
            se, supe = self.sim(qt, e)
            sb, supb = self.sim(qt, b)
            ce, cb = self._same_column(e, b, qt)
            if ce is None:
                continue
            out.append(Program(op if op != 'sum' else 'sum', [_operand(e, ce), _operand(b, cb)], min(se, sb) + 0.08,
                               min(supe, supb), 'two dated rows, one column'))
        return out

    def _same_column(self, a: RowFact, b: RowFact, qt):
        """the pair of cells (one from each row) in the same column that best matches the question's column words"""
        best = None
        for i, ca in enumerate(a.cells):
            for cb in b.cells:
                if abs(ca.x1 - cb.x1) <= 12:
                    col = set(tokens(ca.col)) if ca.col else set()
                    hit = sum(self.idf(t) for t in qt if t in col)
                    if hit:                  # a header that mostly says something else is a weak match
                        qs = set(qt)
                        hit = max(0.0, hit - 0.5 * sum(self.idf(t) for t in col if t not in qs))
                    key = (hit, -i)
                    if best is None or key > best[0]:
                        best = (key, ca, cb)
                    break
        return (best[1], best[2]) if best else (None, None)

    # beginning and end balance of one year column
    def _rollforward(self, facts, qt, op, years, low):
        out = []
        if op not in ('pct_change', 'diff') or not years:
            return out
        ys = sorted(years)
        y_new, y_old = ys[-1], ys[0]
        by_page = {}
        for f in facts:
            if (f.begin or f.end) and f.cells and not f.lyears:
                by_page.setdefault((f.doc_id, f.page), []).append(f)
        for rows in by_page.values():
            begs = [f for f in rows if f.begin and not f.end]
            ends = [f for f in rows if f.end and not f.begin]
            for e in ends:
                for b in begs:
                    ce = next((c for c in e.cells if c.year == y_new), None)
                    cb = next((c for c in b.cells if c.year == y_old), None)
                    if ce is None or cb is None:
                        continue
                    se, supe = self.sim(qt, e)
                    sb, supb = self.sim(qt, b)
                    bonus = 0.12 if (len(ys) == 1 or re.search(r'beginning|start of', low)) else 0.0
                    if re.search(r'(?:beginning|start) of (?:fiscal )?(?:year )?%d\b.*\bend of (?:fiscal )?(?:year )?%d\b' % (y_old, y_new), low):
                        bonus = 0.3
                    out.append(Program(op, [_operand(e, ce), _operand(b, cb)], min(se, sb) + bonus, min(supe, supb),
                                       'beginning and end balance'))
        return out

    # "X is what percent of Y", "ratio of X to Y": two rows, one column
    def _part_whole(self, facts, low, op, years):
        out = []
        pw = split_part_whole(low)
        if not pw:
            return out
        ta, tb = tokens(pw[0], keep_ops=False), tokens(pw[1], keep_ops=False)
        if not ta or not tb:
            return out
        y = years[-1] if years else None
        ra, rb = self._rank(facts, ta, 6), self._rank(facts, tb, 6)
        for sa, supa, fa in ra:
            for sb, supb, fb in rb:
                if fa.doc_id != fb.doc_id or fa.page != fb.page or fa.idx == fb.idx:
                    continue
                for ca in fa.cells:
                    cb = next((c for c in fb.cells if abs(c.x1 - ca.x1) <= 12), None)
                    if cb is None:
                        continue
                    if y is not None and ca.year not in (y, None):
                        continue
                    bonus = 0.1 if (y is not None and ca.year == y) else 0.0
                    out.append(Program(op, [_operand(fa, ca), _operand(fb, cb)], min(sa, sb) + bonus, min(supa, supb),
                                       'part and whole rows, one column'))
                    break
        return out

    # "what percent of total ... is X": the best row and the total row of its table
    def _part_total(self, facts, ranked, qt, op, years):
        out = []
        if op != 'pct_of':
            return out
        y = years[-1] if years else None
        totals = {}
        for f in facts:
            if f.total and f.cells:
                totals.setdefault((f.doc_id, f.page), []).append(f)
        year_rows = {}
        for f in facts:                      # maturity tables: rows labelled by a year, or "Thereafter"
            if f.cells and (re.fullmatch(r'(?:fiscal )?(?:19|20)\d{2}', clean(f.label).lower().strip()) or f.after):
                year_rows.setdefault((f.doc_id, f.page), []).append(f)
        for s, sup, rf in ranked:
            if rf.total:
                continue
            for tf in totals.get((rf.doc_id, rf.page), []):
                if tf.y0 < rf.y0 and not (tf.y0 > rf.y0):
                    pass
                for ca in rf.cells:
                    if y is not None and ca.year not in (y, None):
                        continue
                    cb = next((c for c in tf.cells if abs(c.x1 - ca.x1) <= 12), None)
                    if cb is None:
                        continue
                    near = 0.05 if tf.y0 > rf.y0 else 0.0
                    out.append(Program(op, [_operand(rf, ca), _operand(tf, cb)], s * 0.9 + near, sup, 'row and the total of its table'))
                    break
        if years:
            after = bool(re.search(r'\bafter\b|thereafter|beyond', ' '.join(qt)) or 'after' in qt)
            for key, rows in year_rows.items():
                tots = totals.get(key, [])
                if not tots:
                    continue
                pick = None
                if after:
                    pick = next((f for f in rows if f.after), None)
                if pick is None:
                    pick = next((f for f in rows if f.lyears and f.lyears[0] in years), None)
                if pick is None:
                    continue
                tf = max(tots, key=lambda f: f.y0)
                ca = pick.cells[0]
                cb = next((c for c in tf.cells if abs(c.x1 - ca.x1) <= 12), None)
                if cb is None:
                    continue
                s, sup = self.sim(qt, tf)
                out.append(Program(op, [_operand(pick, ca), _operand(tf, cb)], 0.35 + 0.5 * s, max(sup, 0.3), 'year row and total of a schedule'))
        return out

    # amounts in a sentence: "$97 million, $148 million and $107 million in 2016, 2015 and 2014, respectively"
    def _prose(self, doc_ids, qt, op, years):
        out = []
        ys = sorted(years)
        if len(ys) == 1 and op in ('pct_change', 'diff'):
            ys = [ys[0] - 1, ys[0]]
        if len(ys) < 2:
            return out
        if op == 'sum' and len(ys) == 2 and ys[1] - ys[0] > 1:
            ys = list(range(ys[0], ys[1] + 1))
        qs = set(qt)
        tot = sum(self.idf(t) for t in qt) or 1.0
        for d in doc_ids:
            for pf in self.index.docs[d].prose:
                by_year = {}
                for v in pf.values:
                    if v.year is not None and v.year not in by_year:
                        by_year[v.year] = v
                if not all(y in by_year for y in ys):
                    continue
                st = set(tokens(pf.text))
                cov = sum(self.idf(t) for t in qs if t in st) / tot
                if cov <= 0:
                    continue

                def opd(v):
                    return Operand(v.value, d, pf.page, v.bbox, v.text, pf.text[:60], v.year, v.pct, v.scale, 'prose')
                if op in ('sum', 'avg'):
                    ops = [opd(by_year[y]) for y in ys]
                else:
                    ops = [opd(by_year[ys[-1]]), opd(by_year[ys[0]])]
                out.append(Program(op, ops, 0.6 * cov + 0.1, cov, 'amounts and years in one sentence'))
        return out

    # schedules whose rows are labelled by year ("2016  27,000,000  $3.57" / "2017  12,000,000  2.92")
    def _year_rows(self, facts, qt, op, years):
        out = []
        ys = sorted(set(years))
        if len(ys) < 2:
            return out
        by_page = {}
        for f in facts:
            if f.cells and len(f.lyears) == 1 and f.lyears[0] in ys and \
                    re.fullmatch(r'(?:fiscal |fy ?)?(?:19|20)\d{2}', clean(f.label).lower().strip()):
                by_page.setdefault((f.doc_id, f.page), {}).setdefault(f.lyears[0], f)
        tot = sum(self.idf(t) for t in qt) or 1.0
        for rows in by_page.values():
            if ys[0] not in rows or ys[-1] not in rows:
                continue
            new, old = rows[ys[-1]], rows[ys[0]]
            cn, co = self._same_column(new, old, qt)
            if cn is None:
                continue
            ctx = new.ct | old.ct
            cov = sum(self.idf(t) for t in qt if t in ctx) / tot
            if op == 'ratio':                 # "ratio of the 2016 amount to 2017": the order of mention
                first = years[0]
                if first not in rows:        # the year named first has no row in this schedule
                    continue
                a, b = (rows[first], rows[ys[-1] if first == ys[0] else ys[0]])
                ca, cb = self._same_column(a, b, qt)
                ops = [_operand(a, ca), _operand(b, cb)]
            elif op in ('sum', 'avg'):
                sel = [rows[y] for y in ys if y in rows]
                ops = []
                for r in sel:
                    c1, _ = self._same_column(r, new, qt)
                    if c1 is not None:
                        ops.append(_operand(r, c1))
            else:
                ops = [_operand(new, cn), _operand(old, co)]
            if len(ops) >= 2:
                out.append(Program(op, ops, 0.3 + 0.4 * cov, max(cov, 0.3), 'rows labelled by year'))
        return out

    # numbers the question itself states in brackets, verified in the filings: "(554,551) ... (750,826)"
    def propose_stated(self, q, use_inj: bool = False):
        from .pdf_parse import parse_number
        text = clean(q.text)
        found = []
        for m in re.finditer(r'\(\s*(\$?\s?-?\d[\d,]*(?:\.\d+)?\s?%?)\s*\)', text):
            tok = m.group(1).replace(' ', '')
            if re.fullmatch(r'(?:19|20)\d{2}', tok):
                continue
            pn = parse_number(tok)
            if pn is None:
                continue
            before = years_in(text[:m.start()])
            found.append((pn[0], before[-1] if before else None))
        if len(found) != 2 or not q.companies or found[0][1] is None or found[1][1] is None or found[0][1] == found[1][1]:
            return None
        qt = tokens(text, keep_ops=False)
        ops = []
        for value, year in found:
            best = None
            for c in q.companies:
                d = self.router.filing(c, year)
                docs = [d['doc_id']] if d else []
                docs += [x['doc_id'] for x in self.router.filings(c) if x['doc_id'] not in docs]
                for rank, doc_id in enumerate(docs):
                    for rf in self.facts(doc_id, use_inj):
                        for cell in rf.cells:
                            if abs(abs(cell.value) - abs(value)) > 1e-9:
                                continue
                            s, _ = self.sim(qt, rf)
                            key = (rank == 0, cell.year == year, s, -rf.page, -rf.y0)
                            if best is None or key > best[0]:
                                best = (key, _operand(rf, cell))
                    for pf in self.index.docs[doc_id].prose:
                        for v in pf.values:
                            if abs(abs(v.value) - abs(value)) > 1e-9:
                                continue
                            st = set(tokens(pf.text))
                            s = sum(self.idf(t) for t in qt if t in st) / (sum(self.idf(t) for t in qt) or 1.0)
                            key = (rank == 0, v.year == year, s * 0.9, -pf.page, -v.y0)
                            if best is None or key > best[0]:
                                best = (key, Operand(v.value, doc_id, pf.page, v.bbox, v.text, pf.text[:60], year, v.pct, v.scale, 'prose'))
            if best is None:
                return None
            ops.append((year, best[1]))
        ops.sort(key=lambda t: -t[0])
        op = classify_op(text)
        if op not in ('pct_change', 'diff', 'ratio', 'pct_of'):
            op = 'diff'
        prog = Program(op, [ops[0][1], ops[1][1]], 1.0, 1.0, 'values stated in the question, located in the filings')
        prog.formula = FORMULA[op]
        return prog

    def _lookup(self, ranked, years, op):
        out = []
        y = years[-1] if years else None
        for s, sup, rf in ranked[:3]:
            pick = [c for c in rf.cells if c.year == y] or rf.cells[:1]
            out.append(Program('lookup', [_operand(rf, pick[0])], s * (1.0 if op == 'lookup' else 0.5), sup,
                               'best row' + ('' if op == 'lookup' else ' (fallback: operation not resolved)')))
        return out
