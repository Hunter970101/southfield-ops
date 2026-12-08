"""
Fail if anything in the repository looks like it came from the real business.

Two kinds of check:

1. Patterns that are never right in a public repo: email addresses outside the
   example domains, NZ mobile numbers, API keys and tokens, private keys.
2. A denylist of the real names this project must never contain - customers,
   staff, the company, its suppliers, hostnames. That list is itself sensitive,
   so it is not in the repository: it is read from `.denylist` (gitignored) or
   from the file named by $DENYLIST. CI provides it as a secret. Without it,
   only the patterns run, and the script says so.

    python scripts/check_sensitive.py            # tracked files (git ls-files)
    python scripts/check_sensitive.py --all      # every file under the repo
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {'.git', '.venv', 'node_modules', '__pycache__', '.pytest_cache', 'var'}
SKIP_FILES = {'.denylist', 'check_sensitive.py'}
TEXT_EXT = {'.py', '.js', '.mjs', '.json', '.md', '.html', '.css', '.txt', '.toml', '.yaml', '.yml', '.sql',
            '.csv', '.sh', '.cfg', '.ini', ''}

PATTERNS = [
    ('email outside example domains',
     re.compile(r'[\w.+-]+@(?!example\.(com|org|net)\b)(?:[\w-]+\.)+[A-Za-z]{2,}\b'), None),
    ('NZ mobile number', re.compile(r'(?<![\w-])(\+?64[ -]?|0)2[0-9][ -]?\d{3}[ -]?\d{3,4}(?![\w-])'), None),
    ('API key or token', re.compile(r'\b(sk-[A-Za-z0-9_-]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}'
                                    r'|xox[bap]-[A-Za-z0-9-]{20,}|AKIA[0-9A-Z]{16}|\d{8,10}:AA[A-Za-z0-9_-]{30,})'), None),
    ('private key', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----'), None),
]
# Addresses that are fine to publish.
ALLOWED_EMAILS = {'noreply@anthropic.com'}


def files(all_files):
    if not all_files:
        try:
            out = subprocess.run(['git', 'ls-files', '-co', '--exclude-standard'], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout
            return [os.path.join(ROOT, p) for p in out.splitlines()]
        except Exception:
            pass
    paths = []
    for d, dirs, fs in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        paths += [os.path.join(d, f) for f in fs]
    return paths


def denylist():
    path = os.environ.get('DENYLIST') or os.path.join(ROOT, '.denylist')
    if not os.path.exists(path):
        return None
    terms = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            t = line.strip()
            if t and not t.startswith('#'):
                terms.append(t)
    return terms


def main():
    terms = denylist()
    deny = [re.compile(r'(?<![\w])%s(?![\w])' % re.escape(t), re.I) for t in terms or []]
    problems = []
    for p in files('--all' in sys.argv):
        rel = os.path.relpath(p, ROOT).replace(os.sep, '/')
        if os.path.basename(p) in SKIP_FILES or os.path.splitext(p)[1].lower() not in TEXT_EXT:
            continue
        if any(part in SKIP_DIRS for part in rel.split('/')):
            continue
        try:
            text = open(p, encoding='utf-8').read()
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for label, rx, _ in PATTERNS:
                for m in rx.finditer(line):
                    if label.startswith('email') and m.group(0).lower() in ALLOWED_EMAILS:
                        continue
                    problems.append('%s:%d: %s: %s' % (rel, n, label, m.group(0)))
            for t, rx in zip(terms or [], deny):
                if rx.search(line):
                    # Say which line, never which term: the log may be public.
                    problems.append('%s:%d: denylisted name (entry %d of .denylist)' % (rel, n, terms.index(t) + 1))
    if terms is None:
        print('note: no .denylist found - checked patterns only. Real names are not checked.')
    for line in problems:
        print(line)
    print('%d problem(s)' % len(problems))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
