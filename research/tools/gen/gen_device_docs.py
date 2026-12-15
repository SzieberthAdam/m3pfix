"""Fill the generated parts of the device-change docs from the m3pfix sources.

Usage (from the repo root): python -E -P research/tools/gen/gen_device_docs.py

- docs/mods/<id>.md: between `<!-- generated:bytes -->` and `<!-- /generated:bytes -->`, every byte range
  the mod writes (src/mods.c), with the containing function, the factory and the patched bytes, and their
  disassembly (code in .text) or a hex/ASCII dump (data).
- docs/permanent-adb.md: between `<!-- generated:script -->` and `<!-- /generated:script -->`, the boot
  script exactly as m3pfix writes it (ADB_BOOT_SCRIPT in src/player_patch.c).

Function names come from the symbol table of the stock player at firmware/rootfs/out/usr/project/bin/player
when it is present (it is not in git); without it the names are left out.
"""
import bisect
import codecs
import os
import re
import sys

from capstone import CS_ARCH_MIPS, CS_MODE_LITTLE_ENDIAN, CS_MODE_MIPS32, Cs

BASE = 0x400000
TEXT = (0x418c90, 0x9f7980)
PLAYER = 'firmware/rootfs/out/usr/project/bin/player'
MD = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def c_string(lit):
    """Decode the concatenated C string literals in lit (hex and simple escapes only)."""
    out = b''
    for part in re.findall(r'"((?:[^"\\]|\\.)*)"', lit, re.S):
        out += codecs.escape_decode(part.encode('latin-1'))[0]
    return out


def load_symbols():
    if not os.path.exists(PLAYER):
        return None
    from elftools.elf.elffile import ELFFile
    f = ELFFile(open(PLAYER, 'rb'))
    syms = sorted((s['st_value'], s['st_size'], s.name) for s in f.get_section_by_name('.symtab').iter_symbols()
                  if s['st_info']['type'] == 'STT_FUNC' and s['st_value'])
    return syms


SYMS = load_symbols()
STARTS = [s[0] for s in SYMS] if SYMS else []
BYADDR = {a: n for a, _, n in SYMS} if SYMS else {}


def where(va):
    if not SYMS:
        return ''
    i = bisect.bisect_right(STARTS, va) - 1
    if i < 0:
        return ''
    a, size, name = SYMS[i]
    if va >= a + max(size, 4):
        return ''
    return f'{name}+0x{va - a:x}'


def dis(data, va):
    lines = []
    for ins in MD.disasm(data, va):
        txt = f'{ins.mnemonic} {ins.op_str}'.strip()
        if ins.mnemonic in ('jal', 'j') and SYMS:
            t = int(ins.op_str, 16)
            if t in BYADDR:
                txt += f'   ; {BYADDR[t]}'
        lines.append(f'{ins.address:08x}: {ins.bytes.hex()}  {txt}')
    if len(lines) * 4 != len(data):
        lines.append(f'(+{len(data) - len(lines) * 4} bytes not decoded)')
    return lines


def hexdump(data, va):
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i:i + 16]
        asc = ''.join(chr(c) if 32 <= c < 127 else '.' for c in chunk)
        lines.append(f'{va + i:08x}: {chunk.hex(" "):<47}  {asc}')
    return lines


def parse_mods(src):
    """Return {mod id: [(file offset, orig bytes, new bytes)]} with neighbouring rows merged."""
    mods = {}
    for m in re.finditer(r'static const ModEdit E_\w+\[\] = \{ /\* (\w+),.*?\n(.*?)\n\};', src, re.S):
        rows = []
        for e in re.finditer(r'\{\s*(0x[0-9a-f]+)u,\s*(\d+),\s*((?:"(?:[^"\\]|\\.)*"\s*)+),\s*((?:"(?:[^"\\]|\\.)*"\s*)+)\}',
                             m.group(2), re.S):
            off, n = int(e.group(1), 16), int(e.group(2))
            o, r = c_string(e.group(3)), c_string(e.group(4))
            assert len(o) == n and len(r) == n, (m.group(1), hex(off))
            if rows and rows[-1][0] + len(rows[-1][1]) == off:
                rows[-1] = (rows[-1][0], rows[-1][1] + o, rows[-1][2] + r)
            else:
                rows.append((off, o, r))
        mods[m.group(1)] = rows
    return mods


def bytes_block(rows):
    out = []
    total = sum(len(o) for _, o, _ in rows)
    out.append(f'{len(rows)} byte range(s), {total} bytes in all, in `/usr/project/bin/player` (file offset = VA − 0x400000).')
    out.append('')
    for off, o, r in rows:
        va = off + BASE
        code = TEXT[0] <= va < TEXT[1]
        w = where(va)
        out.append(f'#### VA 0x{va:x} (file offset 0x{off:x}), {len(o)} bytes' + (f', in `{w}`' if w else ''))
        out.append('')
        if code and len(o) % 4 == 0:
            changed = [i for i in range(0, len(o), 4) if o[i:i + 4] != r[i:i + 4]]
            out.append(f'Code; {len(changed)} of {len(o) // 4} words change.')
            out.append('')
            out.append('Factory:')
            out.append('')
            out.append('```text')
            out += dis(o, va)
            out.append('```')
            out.append('')
            out.append('Patched:')
            out.append('')
            out.append('```text')
            out += dis(r, va)
            out.append('```')
        else:
            out.append('Data.')
            out.append('')
            out.append('Factory:')
            out.append('')
            out.append('```text')
            out += hexdump(o, va)
            out.append('```')
            out.append('')
            out.append('Patched:')
            out.append('')
            out.append('```text')
            out += hexdump(r, va)
            out.append('```')
        out.append('')
    return '\n'.join(out).rstrip('\n')


def fill(path, tag, body):
    s = open(path, encoding='utf-8').read()
    a, b = f'<!-- generated:{tag} -->', f'<!-- /generated:{tag} -->'
    if a not in s:                                         # the page lists its edits in a table of its own
        return False
    i, j = s.index(a) + len(a), s.index(b)
    s = s[:i] + '\n\n' + body + '\n\n' + s[j:]
    open(path, 'w', encoding='utf-8', newline='').write(s)
    return True


def main():
    src = open('src/mods.c', encoding='utf-8').read()
    mods = parse_mods(src)
    mods['N3'] = [r for r in mods['N3b'] if BASE + r[0] == 0x69fef0]     # N3 is three words inside N3b's switch
    done = []
    for mid, rows in mods.items():
        p = f'docs/mods/{mid}.md'
        if os.path.exists(p):
            if fill(p, 'bytes', bytes_block(rows)):
                done.append(mid)
        else:
            print('no doc yet:', p)
    pp = open('src/player_patch.c', encoding='utf-8').read()
    m = re.search(r'static const char \*ADB_BOOT_SCRIPT =\s*((?:"(?:[^"\\]|\\.)*"\s*)+);', pp, re.S)
    script = c_string(m.group(1)).decode('utf-8')
    if os.path.exists('docs/permanent-adb.md'):
        fill('docs/permanent-adb.md', 'script', '```sh\n' + script.rstrip('\n') + '\n```')
        done.append('permanent-adb')
    print('filled:', ' '.join(done), '' if SYMS else '(no symbols: firmware/ missing)')


if __name__ == '__main__':
    sys.exit(main())
