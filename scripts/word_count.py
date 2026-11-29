"""Word count for REPORT.md, counted the way `wc -w` counts: every whitespace-separated token, including table
pipes and diagram arrows. Two numbers are printed: everything (strict), and everything except fenced code blocks
(the diagram). The check uses the strict number.

    python scripts/word_count.py REPORT.md --max 900
"""
import argparse
import re
import sys


def count(text):
    """the same count as `wc -w`: every whitespace-separated token, table pipes and arrows included"""
    return len(text.split())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--max', type=int, default=900)
    a = ap.parse_args()
    text = open(a.path, encoding='utf-8').read()
    strict = count(text)
    no_code = count(re.sub(r'```.*?```', ' ', text, flags=re.S))
    print(f'{a.path}: {strict} words (strict), {no_code} without fenced blocks; limit {a.max}')
    return 0 if strict <= a.max else 1


if __name__ == '__main__':
    sys.exit(main())
