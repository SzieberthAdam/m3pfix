"""Check that every relative Markdown link in the repo points at an existing file (anchors not checked).

Usage (from the repo root): python -E -P research/tools/dev/check_links.py
"""
import os
import re
import sys

bad = 0
for top in ('.',):
    for d, dirs, fs in os.walk(top):
        dirs[:] = [x for x in dirs if x not in ('.git', 'firmware', 'build', 'm3pfix-data', 'claude')]
        for f in fs:
            if not f.endswith('.md'):
                continue
            p = os.path.join(d, f)
            text = open(p, encoding='utf-8').read()
            text = re.sub(r'```.*?```', '', text, flags=re.S)
            for m in re.finditer(r'\]\(([^)\s]+)\)', text):
                t = m.group(1)
                if re.match(r'[a-z]+:', t) or t.startswith('#'):
                    continue
                path = os.path.normpath(os.path.join(d, t.split('#')[0]))
                if not os.path.exists(path):
                    print(f'{p}: {t}')
                    bad += 1
print('broken links:', bad)
sys.exit(1 if bad else 0)
