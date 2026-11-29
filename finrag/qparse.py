"""Question -> structured query.

The parser fills slots; it does not match whole sentences. Companies are found with the alias table anywhere in the
text, line items are whatever sits in quotation marks (or, when a question has no quotes, the longest row labels of
the routed company's filings that occur in it), years get a role from the words around them, and the operation comes
from keywords. A rewording that keeps the slots keeps the answer (tests/test_pipeline_synthetic.py, paraphrase test).

Three kinds of question come out:
  frame     a line item is named; op is lookup | original | delta | growth | growth_gap | cagr | ratio | diff
  prefixed  "Company, annual report (Form 10-K) for fiscal year Y: free-form question"
  open      anything else (long questions over full filings, undisclosed-metric questions)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .compute import parse_rounding
from .guard import sanitise_question
from .textnorm import clean, squash, tokens

_Y = r'((?:19|20)\d{2})'
_FISCAL = r'(?:fiscal\s*year\s*|fiscal\s*|fy\s*-?\s*)'
_REPORT = r'(?:annual\s+report|form\s+10-?k|10-?k)'
_REPORT_FY = re.compile(_REPORT + r'(?:\s*\(form\s+10-?k\))?\s*(?:for|of)\s*(?:the\s*)?' + _FISCAL + r'?' + _Y, re.I)
_FY_REPORT = re.compile(_FISCAL + _Y + r'\s*' + _REPORT, re.I)
_PREFIX = re.compile(r'^\s*(?P<c>.{2,80}?),\s*' + _REPORT + r'(?:\s*\(form\s+10-?k\))?\s*(?:for|of)\s*(?:the\s*)?' + _FISCAL + r'?'
                     + r'(?P<fy>(?:19|20)\d{2})\s*:\s*(?P<q>.+)$', re.I | re.S)
_ANY_YEAR = re.compile(r'(?<![\d.,$])(?:fy\s*-?\s*)?' + _Y + r'(?!\d|,\d|\.\d)', re.I)

_ORIGINAL = re.compile(r'\boriginal(?:ly)?\b|as first reported|initially reported|first reported|'
                       r'before any (?:subsequent |later )?(?:amendment|restatement)|prior to (?:any |the )?(?:amendment|restatement)|'
                       r'pre-?restatement|as originally filed', re.I)
_RESTATE = re.compile(r'restat|amend|revis(?:ed|ion)|correct(?:ed|ion)', re.I)
_DELTA = re.compile(r'\bchange\b|\bminus\b|\bdiffer|by how much|size of the (?:revision|restatement)|\bimpact\b|\badjust', re.I)
_CAGR = re.compile(r'compound(?:ed)? annual growth|\bcagr\b|annuali[sz]ed growth', re.I)
_GROWTH = re.compile(r'\bgrowth\b|\bgrew\b|\bgrow\b|year-over-year|yoy\b', re.I)
_POINTS = re.compile(r'percentage points?|\bpp\b|\bpoints\b', re.I)
_RATIO = re.compile(r'\bratio of\b|\bdivided by\b|as a (?:percent|percentage|share) of', re.I)
_DIFF = re.compile(r'\bdifference\b|\bminus\b|how much (?:more|higher|lower|greater|less)|\bexceed', re.I)

# words that belong to the frame, not to a line item; ignored when testing whether an unquoted question names a row
_FRAME_WORDS = frozenset(tokens('''original originally amendment restatement restated later subsequent current figure growth rate
difference point points compound cagr change minus round rounded decimal place places two one express compute give taking before
any most did each differ using value values reported report reports what was were is are for from its their between and that
compared with according latest revised corrected first filed filing year-over-year percentage''', keep_stop=True))


@dataclass
class Query:
    raw: str
    text: str                                   # sanitised question
    dropped: list = field(default_factory=list) # hostile sentences removed by the guard
    kind: str = 'open'                          # frame | prefixed | open
    op: str = 'freeform'
    companies: list = field(default_factory=list)
    labels: list = field(default_factory=list)
    label_source: str = 'none'                  # quoted | curly | inventory | none
    years: list = field(default_factory=list)   # value years
    filing_years: list = field(default_factory=list)
    as_reported: bool = False
    round: int | None = None
    body: str = ''                              # the free-form part (after the prefix, or the whole text)


def quoted_labels(raw: str):
    """(labels, source). Straight double quotes first (curly quotes may sit inside such a label); otherwise
    balanced curly quotes."""
    straight = [s.strip() for s in re.findall(r'"([^"]+)"', raw) if _can_be_label(s)]
    if straight:
        return straight, 'quoted'
    out, depth, start = [], 0, None
    for i, ch in enumerate(raw):
        if ch == '“':
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == '”' and depth:
            depth -= 1
            if depth == 0 and start is not None:
                out.append(raw[start:i].strip())
                start = None
    out = [s for s in out if _can_be_label(s)]
    return (out, 'curly') if out else ([], 'none')


def _can_be_label(s: str) -> bool:
    """a quoted string with no letters ("42"), or an all-capitals token with an underscore, is not a line item"""
    s = s.strip()
    return bool(s) and bool(re.search(r'[A-Za-z]', s)) and not re.fullmatch(r'[A-Z0-9]+(?:_[A-Z0-9]+)+', s)


def _strip_spans(text: str, labels):
    """the question with quoted line items blanked out, so words and years inside a label are not read as slots"""
    out = text
    for lab in labels:
        for quoted in ('"' + lab + '"', '“' + lab + '”'):
            out = out.replace(quoted, ' " " ')
    return out


def _year_roles(text: str):
    """(filing years, value years, text without report phrases) in order of appearance"""
    filing, spans = [], []
    for rx in (_REPORT_FY, _FY_REPORT):
        for m in rx.finditer(text):
            spans.append((m.start(), m.end(), int(m.group(1))))
    spans.sort()
    kept, last_end = [], -1
    for s, e, y in spans:
        if s >= last_end:
            kept.append((s, e, y))
            last_end = e
    rest, pos = [], 0
    for s, e, y in kept:
        filing.append(y)
        rest.append(text[pos:s])
        pos = e
    rest.append(text[pos:])
    rest = ' '.join(rest)
    values = [int(m.group(1)) for m in _ANY_YEAR.finditer(rest)]
    return filing, values, rest


def _pair(text: str):
    m = (re.search(r'from\s+' + _FISCAL + r'?' + _Y + r'\s+to\s+' + _FISCAL + r'?' + _Y, text, re.I)
         or re.search(_Y + r'\s*-\s*to\s*-\s*' + _Y, text, re.I)
         or re.search(r'between\s+' + _FISCAL + r'?' + _Y + r'\s+and\s+' + _FISCAL + r'?' + _Y, text, re.I))
    return [int(m.group(1)), int(m.group(2))] if m else None


def inventory_labels(text: str, company_alias_spans, inventory):
    """line items named without quotes: the longest row labels of the routed filings that occur in the question.
    `inventory` maps a squashed label to its printed text. Returns [] unless the labels cover most of what the
    question says besides its frame words, so "total water consumption at its manufacturing sites" is not captured
    by a row called "Manufacturing"."""
    body = clean(text)
    for _, alias, s, e in sorted(company_alias_spans, key=lambda x: -x[2]):
        body = body[:s] + ' ' + body[e:]
    sq = squash(_ANY_YEAR.sub(' ', body))
    cands = [(k, sq.find(k)) for k in inventory if len(k) >= 8 and k in sq]
    cands.sort(key=lambda kp: (-len(kp[0]), kp[1], kp[0]))
    taken, spans = [], []
    for k, p in cands:
        if all(p + len(k) <= s or p >= e for s, e in spans):
            taken.append((p, k))
            spans.append((p, p + len(k)))
    if not taken:
        return []
    taken.sort()
    labels = [inventory[k] for _, k in taken]
    content = [t for t in tokens(_ANY_YEAR.sub(' ', body)) if t not in _FRAME_WORDS]
    if not content:
        return labels
    covered = set(t for lab in labels for t in tokens(lab))
    share = sum(1 for t in content if t in covered) / len(content)
    return labels if share >= 0.6 else []


def parse(question: str, router, inventory_for=None, sanitise: bool = True) -> Query:
    """`router` resolves company names; `inventory_for(company keys)` returns {squashed label: printed label} for the
    companies' filings and is only consulted when the question has no quotation marks."""
    if sanitise:
        text, dropped = sanitise_question(question)
    else:
        text, dropped = question.strip(), []
    q = Query(raw=question, text=text, dropped=dropped, body=text)
    q.round = parse_rounding(text)
    m = _PREFIX.match(text)
    if m and router.company_keys(m.group('c')):
        q.kind, q.op = 'prefixed', 'freeform'
        q.companies = router.company_keys(m.group('c'))[:1]
        q.filing_years = [int(m.group('fy'))]
        q.body = m.group('q').strip()
        return q
    spans = router.companies(text)
    q.companies = list(dict.fromkeys(k for k, _, _, _ in spans))
    labels, source = quoted_labels(text)
    if not labels and inventory_for is not None and q.companies:
        labels = inventory_labels(text, spans, inventory_for(q.companies))
        source = 'inventory' if labels else 'none'
    bare = _strip_spans(text, labels) if source in ('quoted', 'curly') else text
    filing, values, rest = _year_roles(bare)
    q.filing_years = filing
    if not labels:
        q.kind, q.op = 'open', 'freeform'
        q.years = list(dict.fromkeys(values))
        return q
    q.kind, q.labels, q.label_source = 'frame', labels, source
    q.as_reported = bool(_ORIGINAL.search(bare)) and not (_RESTATE.search(bare) and _DELTA.search(bare) and
                                                          not re.search(r'before any', bare, re.I))
    uniq = list(dict.fromkeys(labels))
    pair = _pair(rest)
    if _CAGR.search(bare):
        q.op = 'cagr'
        q.years = pair or list(dict.fromkeys(values))[:2]
    elif _GROWTH.search(bare) and (_POINTS.search(bare) or len(uniq) >= 2 or len(q.companies) >= 2):
        q.op = 'growth_gap'
        q.years = pair or list(dict.fromkeys(values))[:2]
    elif _GROWTH.search(bare) and (pair or len(set(values)) >= 2):
        q.op = 'growth'
        q.years = pair or list(dict.fromkeys(values))[:2]
    elif _RESTATE.search(bare) and _DELTA.search(bare) and not re.search(r'before any', bare, re.I):
        q.op = 'delta'
    elif q.as_reported:
        q.op = 'original'
    elif len(uniq) >= 2 and _RATIO.search(bare):
        q.op = 'ratio'
    elif len(uniq) >= 2 and _DIFF.search(bare):
        q.op = 'diff'
    else:
        q.op = 'lookup'
    if not q.years:
        # the value year is a "for fiscal Y" outside any report phrase; if none is left, the filing year
        vals = [int(mm.group(1)) for mm in re.finditer(r'(?:for|in|of|at|during)\s+(?:the\s+)?' + _FISCAL + r'?' + _Y, rest, re.I)]
        if vals:
            q.years = vals[-1:]
        elif values:
            q.years = values[-1:]
        elif filing:
            q.years = filing[:1]
    return q
