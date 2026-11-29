"""Text normalisation shared by the parser, the question frames and the free-form matcher."""
from __future__ import annotations

import re

_TRANS = str.maketrans({
    '’': "'", '‘': "'", '“': '"', '”': '"', '–': '-', '—': '-', '−': '-',
    ' ': ' ', '‐': '-', '‑': '-',
})
_LEADERS = re.compile(r'(\s*\.){3,}\s*')
_FOOT_TAIL = re.compile(r'(\(\s*[a-z0-9]{1,2}\s*\)\s*)+$')
_NON_ALNUM = re.compile(r'[^a-z0-9%$&]+')
YEAR_RE = re.compile(r'(?<![\d.,])((?:19|20)\d{2})(?!\d|,\d|\.\d)')

STOP = frozenset('''a an the of in on at for to from by with and or as is are was were be been being what which who whom whose how
much many did do does has have had will would should could it its this that these those there their than then so if not no into over
under between during per about company companys year years fiscal ended end ending december january february march april may june july
august september october november million millions billion billions thousand thousands percent percentage percentages amount amounts
value values number respectively compared compare according report annual form k based given us usd dollars also due related s
according reported reports what's was'''.split())

# words that name the operation, not the thing measured; dropped before matching a question to row labels
OP_WORDS = frozenset('''change changed changes growth grow grew increase increased increases decrease decreased decreases decline
declined declines ratio difference portion fraction proportion percentual roi rise rose drop dropped reduction'''.split())


def clean(s: str) -> str:
    return s.translate(_TRANS)


def norm(s: str) -> str:
    """lower-case, punctuation to spaces, leader dots and a trailing footnote mark removed"""
    s = clean(s)
    s = _LEADERS.sub(' ', s)
    s = _FOOT_TAIL.sub('', s.strip())
    return _NON_ALNUM.sub(' ', s.lower()).strip()


def squash(s: str) -> str:
    """norm() without spaces: equal for labels that differ only by line breaks, hyphenation or spacing"""
    return norm(s).replace(' ', '')


def stem(t: str) -> str:
    if len(t) > 4 and t.endswith('ies'):
        return t[:-3] + 'y'
    if len(t) > 3 and t.endswith('es') and t[-3] in 'sxz':
        return t[:-2]
    if len(t) > 3 and t.endswith('s') and not t.endswith('ss'):
        return t[:-1]
    return t


_TOKEN = re.compile(r'[a-z]+(?:&[a-z]+)*|\d+(?:\.\d+)?')


def tokens(s: str, keep_stop: bool = False, keep_ops: bool = True) -> list[str]:
    """content tokens for lexical matching: lower-case, letters split from digits, years dropped, light stemming"""
    out = []
    for t in _TOKEN.findall(clean(s).lower().replace('-', ' ')):
        if re.fullmatch(r'(?:19|20)\d{2}', t):
            continue
        if not keep_stop and t in STOP:
            continue
        t = stem(t)
        if not keep_ops and t in OP_WORDS:
            continue
        out.append(t)
    return out


def years_in(s: str) -> list[int]:
    return [int(y) for y in YEAR_RE.findall(s)]
