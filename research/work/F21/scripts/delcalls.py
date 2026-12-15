"""List every call of file-removing libc functions (and system/popen) in the player, with the calling function.
Usage: python -E -P delcalls.py <player>"""
import sys, struct, bisect, re
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
e = ELFFile(open(sys.argv[1], 'rb'))
plt = e.get_section_by_name('.plt'); rel = e.get_section_by_name('.rel.plt')
dsym = e.get_section(rel['sh_link'])
slot2name = {r['r_offset']: dsym.get_symbol(r['r_info_sym']).name for r in rel.iter_relocations()}
d = plt.data(); base = plt['sh_addr']
stub = {}
for o in range(0, len(d) - 8, 4):
    w0, w1 = struct.unpack_from('<II', d, o)
    if w0 >> 16 == 0x3c0f and w1 >> 16 == 0x8df9:      # lui t7 ; lw t9,(t7)
        hi = w0 & 0xffff; lo = w1 & 0xffff
        slot = ((hi << 16) + (lo - 0x10000 if lo & 0x8000 else lo)) & 0xffffffff
        if slot in slot2name: stub[base + o] = slot2name[slot]
want = re.compile(sys.argv[2] if len(sys.argv) > 2 else r'^(unlink|unlinkat|remove|rmdir|rename|system|popen|execv|execl|execvp|execlp|nftw|ftw|truncate|ftruncate)$')
sel = {a: n for a, n in stub.items() if want.match(n)}
print('stubs:', {hex(a): n for a, n in sel.items()})
funcs = sorted((s['st_value'], s['st_size'], s.name) for s in e.get_section_by_name('.symtab').iter_symbols()
               if s['st_info']['type'] == 'STT_FUNC' and s['st_size'])
starts = [f[0] for f in funcs]
def owner(a):
    k = bisect.bisect_right(starts, a) - 1
    return funcs[k][2] if k >= 0 and a < funcs[k][0] + funcs[k][1] else '?'
t = e.get_section_by_name('.text')
md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.skipdata = True
for x in md.disasm(t.data(), t['sh_addr']):
    if x.mnemonic == 'jal':
        tg = int(x.op_str, 16)
        if tg in sel: print(f'{x.address:#x} {sel[tg]:8} {owner(x.address)}')
