"""For each call of system/popen/remove/unlink/rename: the string literal (if any) loaded into $a0 just before.
Usage: python -E -P sysargs.py <player>"""
import sys, re, bisect, struct
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
p = sys.argv[1]; e = ELFFile(open(p, 'rb')); img = open(p, 'rb').read()
STUBS = {0xac6fd0: 'system', 0xac7280: 'popen', 0xac7c30: 'remove', 0xac7890: 'unlink', 0xac70e0: 'rename',
         0xac6c30: 'sprintf'}
funcs = sorted((s['st_value'], s['st_size'], s.name) for s in e.get_section_by_name('.symtab').iter_symbols()
               if s['st_info']['type'] == 'STT_FUNC' and s['st_size'])
starts = [f[0] for f in funcs]
def owner(a):
    k = bisect.bisect_right(starts, a) - 1
    return funcs[k][2] if k >= 0 and a < funcs[k][0] + funcs[k][1] else '?'
def cstr(va):
    o = va - 0x400000
    if not 0 <= o < len(img): return None
    s = img[o:img.index(b'\0', o)]
    return s.decode('latin-1') if s and all(32 <= c < 127 for c in s) else None
t = e.get_section_by_name('.text')
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.skipdata = True
lui = {}; strs = {}
for x in md.disasm(t.data(), t['sh_addr']):
    ops = [o.strip() for o in x.op_str.split(',')]
    if x.mnemonic == 'lui': lui[ops[0]] = int(ops[1], 0) << 16
    elif x.mnemonic == 'addiu' and len(ops) == 3 and ops[1] in lui:
        strs[ops[0]] = cstr((lui[ops[1]] + int(ops[2], 0)) & 0xffffffff)
    elif x.mnemonic == 'move' and ops[1] in strs: strs[ops[0]] = strs[ops[1]]
    elif x.mnemonic == 'jal':
        tg = int(ops[0], 16)
        if tg in STUBS and STUBS[tg] != 'sprintf':
            print(f'{x.address:#x} {STUBS[tg]:7} {owner(x.address):32} a0={strs.get("$a0")!r}')
        elif tg in STUBS:
            fmt = strs.get('$a1')
            if fmt and re.search(r'\brm\b|mv |rmdir', fmt): print(f'{x.address:#x} sprintf {owner(x.address):32} fmt={fmt!r}')
        strs = {}
    elif x.mnemonic in ('jr', 'b', 'beqz', 'bnez', 'beq', 'bne'): pass
