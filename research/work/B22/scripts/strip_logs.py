"""Collapse the player's logging boilerplate in a dis.py listing (B22 reading aid).

A log block starts at `jal get_cur_date` and ends after the second fputc ("malloc@@GLIBC_2.0+0x120")
after it; it is replaced by one line with the strings it used.
"""
import sys, re
lines = open(sys.argv[1], encoding='utf-8').read().splitlines()
out, i = [], 0
while i < len(lines):
    l = lines[i]
    if 'get_cur_date' in l and 'jal' in l:
        j, n, strs = i, 0, []
        while j < len(lines) and n < 2:
            m = re.search(r"; '(.*)'$", lines[j].rstrip())
            if m and not m.group(1).startswith('[') and m.group(1) not in ('playing_info_share.c', 'load_image_action'):
                strs.append(m.group(1))
            if 'malloc@@GLIBC_2.0+0x120' in lines[j]:
                n += 1
            j += 1
        out.append(l[:8] + ' LOG ' + ' | '.join(dict.fromkeys(strs)))
        i = j + 1   # skip the delay-slot nop
        continue
    out.append(l)
    i += 1
print('\n'.join(out))
