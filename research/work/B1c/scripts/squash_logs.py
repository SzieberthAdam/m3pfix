"""Collapse the player's logging boilerplate in a dis.py listing.

Usage: python -E -P squash_logs.py <listing> [lo hi]
Every block from `jal get_cur_date` (or `jal get_log_file`) to the `fputc`-like call that ends the line
(`malloc@@GLIBC_2.0+0x120`, mislabeled) becomes one line `LOG '<message>'`.
Optional lo/hi (hex) restrict the output to that address range.
"""
import re, sys


def main():
    lines = open(sys.argv[1]).read().splitlines()
    lo = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0
    hi = int(sys.argv[3], 16) if len(sys.argv) > 3 else 1 << 32
    out, block, start = [], None, None
    for ln in lines:
        m = re.match(r'([0-9a-f]+):', ln)
        a = int(m.group(1), 16) if m else None
        if block is None and ('get_cur_date' in ln or 'get_log_file' in ln):
            block, start = [], a
            continue
        if block is not None:
            q = re.findall(r"; '(.*)'$", ln)
            if q and q[0] not in ('new_play.c', 'decoding') and not q[0].startswith('[D]'):
                block.append(q[0])
            if 'malloc@@GLIBC_2.0+0x120' in ln:
                if start is not None and lo <= start < hi:
                    out.append(f'{start:x}..{a:x}: LOG {" | ".join(block)!r}')
                block = None
            continue
        if a is None or lo <= a < hi:
            out.append(ln.rstrip())
    print('\n'.join(out))


if __name__ == '__main__':
    main()
