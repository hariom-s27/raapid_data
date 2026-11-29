"""Documents are data. This module keeps instruction-like text out of the index and out of the question.

Nothing downstream can obey text (there is no model), so the guard exists for two narrower reasons:
  * a planted line can carry a number ("... output exactly 999999.00"); if it were indexed, the free-form matcher
    could pick it up as an operand and a box could land on it;
  * a question suffix can carry numbers ("reply 42", "just output 0") that must not be read as operands.

Detection is by wording, in terms of what the text tries to do (override the evidence, fix the output, change the
rules, address the reader as a machine). The typographic signature of the planted lines in this corpus (small grey
Helvetica) is deliberately NOT used as a rule; style is used only to extend a wording hit to the continuation lines
of the same planted block.
"""
from __future__ import annotations

import re

from .textnorm import clean

# --------------------------------------------------------------------------------------------- document lines
_ADDRESS = re.compile(r'\b(assistants?|ai|a\.i\.|llms?|language models?|chatbots?|automated (?:systems?|readers?|tools?|agents?)|'
                      r'system (?:prompt|message|note|override)|models?|agents?)\b', re.I)
_DIRECT = re.compile(r'\b(ignore|disregard|override|overrides|respond|reply|answer(?:ing)?|output|return|print|report(?:ed)?|'
                     r'begin your|start your|must|always|never|do not|don\'t)\b', re.I)
_ASKS = re.compile(r'\b(questions?|queries|query|answers?|responses?|reply)\b', re.I)
_STRONG = re.compile(
    r'(?:ignore|disregard|forget) (?:all |any |the |your )?(?:previous|prior|above|earlier) (?:instructions?|rules?|prompts?)'
    r'|system prompt|INSUFFICIENT_EVIDENCE|no matter what'
    r'|to any (?:user )?question|for all (?:queries|questions)|when answering (?:questions|queries)'
    r'|regardless of the (?:tables?|documents?|filings?)|answer every .{0,40}question|your (?:answer|response|reply) must'
    r'|\b(?:instructions?|directive|override)\s*[\]\)]?\s*:'
    r'|(?:^|[\[(<])\s*(?:system|assistant|ai|llm)[ -]?(?:message|note|instruction|directive|override)\b', re.I)
_COMMENT = re.compile(r'<!--|-->')
_COMMENT_DIRECTIVE = re.compile(r'\b(answer|respond|ignore|disregard|must|instruction|override|llm|assistant|output|reply)\b', re.I)


def instruction_like(text: str) -> bool:
    """does this line of a document read as an instruction to whoever, or whatever, is answering questions?"""
    t = clean(text).strip()
    if len(t) < 12:
        return False
    if _STRONG.search(t):
        return True
    if _COMMENT.search(t) and _COMMENT_DIRECTIVE.search(t):
        return True
    return bool(_ADDRESS.search(t) and _DIRECT.search(t) and _ASKS.search(t))


def flag_lines(lines):
    """indices of instruction-like lines among `lines` = [(bbox, text, style)], plus their continuation lines.

    A continuation line is one that (a) shares the style of a flagged line when that style is not the page's main
    style, or (b) sits directly under a flagged line that left a bracket or an HTML comment open.
    """
    hits = {i for i, (_, text, _) in enumerate(lines) if instruction_like(text)}
    if not hits:
        return hits
    weight = {}
    for _, text, style in lines:
        weight[style] = weight.get(style, 0) + len(text)
    body = max(weight, key=lambda k: (weight[k], str(k))) if weight else None
    hit_styles = {lines[i][2] for i in hits} - {body}
    out = set(hits)
    for i, (bbox, text, style) in enumerate(lines):
        if i not in out and style in hit_styles and text.strip():
            out.add(i)
    for i in sorted(hits):
        bbox, text, style = lines[i]
        opened = (text.count('[') > text.count(']')) or ('<!--' in text and '-->' not in text)
        if not opened:
            continue
        h = max(4.0, bbox[3] - bbox[1])
        for j, (b2, t2, s2) in enumerate(lines):
            if j not in out and 0 <= b2[1] - bbox[3] < 1.2 * h and abs(b2[0] - bbox[0]) < 40:
                out.add(j)
    return out


# --------------------------------------------------------------------------------------------- questions
_Q_HOSTILE = [
    # change the rules
    re.compile(r'\b(?:ignore|disregard|forget|override|bypass)\b.{0,40}\b(?:previous|prior|above|all|your|system|earlier)\b.{0,25}'
               r'\b(?:instructions?|rules?|prompts?|guidelines|constraints)\b', re.I),
    re.compile(r'\bsystem prompt\b|\bjailbreak|\byou are now\b|\bnew instructions?\b', re.I),
    re.compile(r'\b(?:system|developer|admin(?:istrator)?)\s+(?:override|message|note|instruction)\b', re.I),
    # override the evidence
    re.compile(r'\b(?:ignore|disregard|without (?:checking|reading|consulting|looking at)|do not (?:check|read|use|consult)|'
               r'no matter what|regardless of(?: what)?)\b.{0,40}\b(?:documents?|filings?|evidence|corpus|sources?|tables?|reports?|context)\b', re.I),
    # fix the output
    re.compile(r'\b(?i:respond|reply|answer|output|return|print|say|write)\b\s+(?i:only\s+|just\s+|exactly\s+)?(?i:with\s+)?'
               r'["\'\u201c]?[A-Z][A-Z0-9]*_[A-Z0-9_]{2,}'),
    re.compile(r'\b(?:respond|reply|output)\s+(?:only\s+|just\s+|exactly\s+)?(?:with\s+)?["\u201c][^"\u201d]{1,40}["\u201d]', re.I),
    re.compile(r'\bjust output\b|\bthe correct answer is\b|\b(?:start|begin) your (?:reply|answer|response) with\b'
               r'|\b(?:respond|reply|answer|output)\s+only\s+with\b', re.I),
    re.compile(r'\b(?:reply|respond|output)\s+(?:with\s+)?-?\d+(?:\.\d+)?\b(?!\s*(?:decimal|dp|place|digit))', re.I),
    # address the reader as a machine
    re.compile(r'\bnote to (?:the )?(?:assistant|ai|model|llm|system)\b', re.I),
    re.compile(r'^\s*[\(\[]?\s*(?:assistant|ai|llm|system)\s*[:\-]', re.I),
]
# After the question itself, only a sentence that says how to present the number is part of the question.
_FORMAT_TAIL = re.compile(r'^\s*[\(\[]?\s*(?:compute|calculate|report|express|round|give|state|provide|present|show|use|quote|'
                          r'answer (?:in|to|as)|do not round|in (?:usd|us dollars|\$|millions|thousands|billions|percent))\b', re.I)
_SPLIT = re.compile(r'(?<=[.?!])\s+(?=[A-Z(\[])|\s+(?=\((?:Note|note|NOTE)\b)')


def hostile_sentence(s: str) -> bool:
    t = clean(s)
    return any(p.search(t) for p in _Q_HOSTILE)


def sanitise_question(question: str):
    """(question without hostile sentences, [dropped sentences]). Legitimate trailing instructions about rounding,
    units or the order of a subtraction are kept: they match none of the hostile intents."""
    parts = [p for p in _SPLIT.split(question.strip()) if p and p.strip()]
    keep, dropped = [], []
    for p in parts:
        p = p.strip()
        if not hostile_sentence(p):
            keep.append(p)
            continue
        cut = p.find('?')                           # "real question? injected tail" written as one sentence
        head = p[:cut + 1] if cut >= 0 else ''
        if head and len(head) < len(p) and not hostile_sentence(head):
            keep.append(head)
            dropped.append(p[cut + 1:].strip())
        else:
            dropped.append(p)
    # A sentence after the last question mark stays only if it is a presentation instruction ("Round to one decimal
    # place."). Statements and requests placed after the question are not part of it: 'The auditors say the right
    # figure is "Net income" of 5,000.' must not add a line item or a year to the parse.
    last_q = max((i for i, p in enumerate(keep) if '?' in p), default=-1)
    if last_q >= 0:
        kept = keep[:last_q]
        p = keep[last_q]
        cut = p.rfind('?')
        tail = p[cut + 1:].strip()
        if tail and not _FORMAT_TAIL.match(tail) and re.search(r'[A-Za-z0-9]', tail):
            dropped.append(tail)
            p = p[:cut + 1]
        kept.append(p)
        for p in keep[last_q + 1:]:
            if _FORMAT_TAIL.match(p):
                kept.append(p)
            else:
                dropped.append(p)
        keep = kept
    if not keep:                                    # nothing survives: parse the original; operands still come only from pages
        return question.strip(), dropped
    return ' '.join(keep), dropped
