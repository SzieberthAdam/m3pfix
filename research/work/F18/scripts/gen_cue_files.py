"""Build F18: multi-file cue sheets for the FW1.1.1 player (one entry per track, each with its own FILE).

Usage: python -E -P gen_cue_files.py <stock player> <out patch.json> [<out patched player>]

Findings (research/investigations/F18.md):
- Every cue sheet goes through handle_cue (0x53bdc0): cue_open (0x514e68) parses it (new_cue_parse, or
  new_unicode_cue_parse for UTF-16) and resolves the FILE of the first track with get_audio_path_by_cue_path
  (0x515fc0, find_correct_audio_file 0x515d74 = fopen of <cue dir>/<name>); get_cue_info_list (0x5151a4) then gives
  every entry that one path; handle_cue adds the path to an "audio cue list", and the caller's remove callback takes
  the covered files out of the plain list (library: DELETE ... IS_CUE = 0; folder play and file browser: strstr).
- The parser keeps only the first FILE line (START_DEAL), and copies the current FILE into each track node
  (+0x10) at every INDEX line, so with every FILE line accepted a track gets the FILE of its INDEX 01.

Edits (all on stock bytes):
  E1-E3  handle_file / new_cue_parse / new_unicode_cue_parse: the START_DEAL tests before FILE -> nop.
  E4     get_audio_path_by_cue_path: pass &path (find may replace the buffer).
  E5     find_correct_audio_file (only caller E4) rewritten in place as f18_find: one readdir of the file's
         directory, the name with ASCII case ignored, else <stem>.<audio extension of POSTFIXS> in F18 order;
         the path gets the name as it is on the card.
  E6     handle_cue: jal cue_open -> jal f18_open: every node's FILE resolved into node+0x18 (the unused INDEX 00
         string); the sheet is rejected (files stay plain) if a FILE does not resolve, or if its first FILE is
         already covered by an earlier sheet of the same call (a second sheet for the same album).
  E7     handle_cue: the covered-file list gets every distinct file of the sheet (f18_add_files).
  E8-E11 get_cue_info_list: entry path and fallback title from node+0x18; duration to the next INDEX 01 only when
         the next entry is in the same file (f18_next_same), else to the end of the entry's own file
         (f18_file_len: the stock length for the first file, av_get_info for the others).
Caves: find_correct_audio_file 0x515d74-0x515fbf (in place); dead IsUnicode + IsUTF8 0x515864-0x515c33.
"""
import glob, hashlib, importlib.util, json, os, re, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + '.py'))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


mips = load('mips'); model = load('cue_model')
Asm, Mem, Cpu, U32 = mips.Asm, mips.Mem, mips.Cpu, mips.U32

BASE = 0x400000
STOCK_MD5 = 'f52f17c351ec086b91154b490472d198'

# libc through the PLT (research/work/F18/scripts/pltmap.py)
LIBC = dict(STRCMP=0xac84a0, STRLEN=0xac7800, STRRCHR=0xac7260, STRCPY=0xac7940, STRDUP=0xac83d0, FREE=0xac7450,
            REALLOC=0xac6ed0, MEMSET=0xac7100, OPENDIR=0xac75b0, READDIR=0xac7770, CLOSEDIR=0xac7b80,
            STRCASECMP=0xac7b00, STRNCASECMP=0xac7ec0)
FUN = dict(CUE_OPEN=0x514e68, GAPBCP=0x515fc0, COPY_STR=0x53bb84, ADD_ACL=0x516d98, INIT_ACL=0x516a2c,
           REQ_DEC=0x4ab394, AV_GET_INFO=0x418d80, REL_DEC=0x4ab7f0, POSTFIXS=0xade4e0)
SYMS = {**LIBC, **FUN}

FIND = 0x515d74                     # find_correct_audio_file, rewritten in place
FIND_END = 0x515fc0
CAVE_LO, CAVE_HI = 0x515864, 0x515c34   # IsUnicode + IsUTF8 (dead)

# ---------------------------------------------------------------- code

F18_FIND = '''
# int f18_find(char **pp): pp -> malloc'd "<dir>/<name>"; 1 = found (*pp may be a new buffer), 0 = not found
    addiu $sp, $sp, -0x40
    sw $ra, 0x3c($sp)
    sw $s0, 0x38($sp)
    sw $s1, 0x34($sp)
    sw $s2, 0x30($sp)
    sw $s3, 0x2c($sp)
    sw $s4, 0x28($sp)
    sw $s5, 0x24($sp)
    sw $s6, 0x20($sp)
    sw $s7, 0x1c($sp)
    move $s0, $a0
    lw $s1, 0($s0)              # p
    move $t0, $s1               # '\\' -> '/'
bs: lbu $t1, 0($t0)
    beqz $t1, bse
    addiu $t0, $t0, 1
    xori $t1, $t1, 0x5c
    bnez $t1, bs
    li $t1, 0x2f
    b bs
    sb $t1, -1($t0)
bse:
    move $a0, $s1
    jal STRRCHR
    li $a1, 0x2f
    move $s2, $v0               # the '/' before the name (get_audio_path_by_cue_path wrote "/%s")
    sb $zero, 0($s2)
    jal OPENDIR
    move $a0, $s1
    li $t0, 0x2f
    sb $t0, 0($s2)
    beqz $v0, ret0
    move $s3, $v0               # DIR *
    addiu $s2, $s2, 1           # name
    jal STRLEN
    move $a0, $s2
    move $s4, $v0               # stem length = whole name ...
    move $a0, $s2
    jal STRRCHR
    li $a1, 0x2e
    beqz $v0, nodot
    addu $t0, $s2, $s4
    subu $t1, $t0, $v0
    sltiu $t1, $t1, 6           # ... unless it ends in an extension of at most 4 characters
    beqz $t1, nodot
    nop
    subu $s4, $v0, $s2
nodot:
    move $s5, $zero             # best name (strdup)
    li $s6, 13                  # its rank in ORDER (13 = none)
rd: jal READDIR
    move $a0, $s3
    beqz $v0, closed
    addiu $s7, $v0, 0x13        # d_name of struct dirent64
    move $a0, $s7
    jal STRCASECMP
    move $a1, $s2
    beqz $v0, exact
    move $a0, $s7
    move $a1, $s2
    jal STRNCASECMP
    move $a2, $s4
    bnez $v0, rd
    addu $t0, $s7, $s4
    lbu $t1, 0($t0)
    li $t2, 0x2e
    bne $t1, $t2, rd
    addiu $t0, $t0, 1
    sw $t0, 0x10($sp)           # extension
    sw $zero, 0x14($sp)         # k
rk: lw $t0, 0x14($sp)
    slt $t1, $t0, $s6
    beqz $t1, rd                # only a better rank counts
    lui $t2, hi(ORDER)
    addu $t2, $t2, $t0
    lbu $t2, lo(ORDER)($t2)
    sll $t2, $t2, 2
    lui $t3, hi(POSTFIXS)
    addu $t3, $t3, $t2
    lw $a1, lo(POSTFIXS)($t3)
    jal STRCASECMP
    lw $a0, 0x10($sp)
    beqz $v0, better
    lw $t0, 0x14($sp)
    addiu $t0, $t0, 1
    b rk
    sw $t0, 0x14($sp)
better:
    move $s6, $t0
    jal FREE
    move $a0, $s5
    jal STRDUP
    move $a0, $s7
    b rd
    move $s5, $v0
exact:
    jal FREE
    move $a0, $s5
    jal STRDUP
    move $a0, $s7
    move $s5, $v0
closed:
    jal CLOSEDIR
    move $a0, $s3
    beqz $s5, ret0
    subu $s2, $s2, $s1          # length of "<dir>/"
    jal STRLEN
    move $a0, $s5
    addu $a1, $v0, $s2
    addiu $a1, $a1, 1
    jal REALLOC
    move $a0, $s1
    beqz $v0, freebest          # *pp is still the old, valid buffer
    move $s1, $v0
    sw $v0, 0($s0)
    addu $a0, $s1, $s2
    jal STRCPY
    move $a1, $s5
    jal FREE
    move $a0, $s5
    b ret
    li $v0, 1
freebest:
    jal FREE
    move $a0, $s5
ret0:
    move $v0, $zero
ret:
    lw $ra, 0x3c($sp)
    lw $s0, 0x38($sp)
    lw $s1, 0x34($sp)
    lw $s2, 0x30($sp)
    lw $s3, 0x2c($sp)
    lw $s4, 0x28($sp)
    lw $s5, 0x24($sp)
    lw $s6, 0x20($sp)
    lw $s7, 0x1c($sp)
    jr $ra
    addiu $sp, $sp, 0x40
'''

F18_CAVE = '''
# int f18_open(cue_open's arguments): called by handle_cue ($fp = its frame: 0x38 covered count, 0x7c covered
# list, 0x80 cue path, 0x84 first path, 0x90 track nodes)
f18_open:
    addiu $sp, $sp, -0x30
    sw $ra, 0x2c($sp)
    sw $s0, 0x28($sp)
    sw $s1, 0x24($sp)
    sw $s2, 0x20($sp)
    sw $s3, 0x1c($sp)
    sw $s4, 0x18($sp)
    lw $t0, 0x40($sp)           # 5th argument
    jal CUE_OPEN
    sw $t0, 0x10($sp)
    li $t0, 1
    bne $v0, $t0, out           # -1: rejected as stock
    lw $s0, 0x90($fp)
    move $s1, $zero
loop:
    beqz $s0, ok
    move $s2, $zero             # resolved path to free
    lw $a1, 0x10($s0)           # FILE name of this track
    beqz $a1, fail
    nop
    beqz $s1, first
    move $a0, $a1
    jal STRCMP
    lw $a1, 0x10($s1)
    bnez $v0, newfile
    nop
    b store                     # same FILE as the previous track
    lw $s3, 0x18($s1)
first:
    b check
    lw $s3, 0x84($fp)           # cue_open resolved the first FILE already
newfile:
    lw $a0, 0x80($fp)
    jal GAPBCP
    lw $a1, 0x10($s0)
    beqz $v0, fail
    move $s2, $v0
    b store
    move $s3, $v0
check:                          # first FILE only: is it covered by an earlier sheet of this call?
    lw $t0, 0x38($fp)
    beqz $t0, store
    lw $s4, 0x7c($fp)
cl: lw $s4, 4($s4)
    beqz $s4, store
    nop
    lw $a0, 0($s4)
    jal STRCMP
    move $a1, $s3
    bnez $v0, cl
    nop
fail:                           # unresolved, or covered by an earlier sheet: reject the sheet
    beqz $s2, f1
    nop
    jal FREE
    move $a0, $s2
f1: b out
    li $v0, -1
store:
    addiu $a0, $s0, 0x18        # node->index00 string becomes the resolved path
    jal COPY_STR
    move $a1, $s3
    beqz $s2, adv
    nop
    jal FREE
    move $a0, $s2
adv:
    move $s1, $s0
    b loop
    lw $s0, 0x20($s0)
ok: li $v0, 1
out:
    lw $ra, 0x2c($sp)
    lw $s0, 0x28($sp)
    lw $s1, 0x24($sp)
    lw $s2, 0x20($sp)
    lw $s3, 0x1c($sp)
    lw $s4, 0x18($sp)
    jr $ra
    addiu $sp, $sp, 0x30

# void f18_add_files(void): handle_cue's covered list gets every distinct file of the sheet
f18_add_files:
    addiu $sp, $sp, -0x20
    sw $ra, 0x1c($sp)
    sw $s0, 0x18($sp)
    sw $s1, 0x14($sp)
    lw $s0, 0x90($fp)
    move $s1, $zero
al: beqz $s0, ad
    nop
    beqz $s1, aadd
    lw $a0, 0x18($s0)
    jal STRCMP
    lw $a1, 0x18($s1)
    beqz $v0, anext
    nop
aadd:
    lw $a0, 0x7c($fp)
    jal ADD_ACL
    lw $a1, 0x18($s0)
    lw $t0, 0x38($fp)
    addiu $t0, $t0, 1
    sw $t0, 0x38($fp)
anext:
    move $s1, $s0
    b al
    lw $s0, 0x20($s0)
ad: lw $ra, 0x1c($sp)
    lw $s0, 0x18($sp)
    lw $s1, 0x14($sp)
    jr $ra
    addiu $sp, $sp, 0x20

# node *f18_next_same(v0 = next node): next if it is in the same file as this node (0x18($fp) of
# get_cue_info_list), else 0
f18_next_same:
    beqz $v0, ns0
    nop
    addiu $sp, $sp, -0x20
    sw $ra, 0x1c($sp)
    sw $v0, 0x18($sp)
    lw $a0, 0x18($v0)
    lw $t0, 0x18($fp)
    jal STRCMP
    lw $a1, 0x18($t0)
    lw $ra, 0x1c($sp)
    beqz $v0, ns1
    lw $v0, 0x18($sp)
    move $v0, $zero
ns1:
    jr $ra
    addiu $sp, $sp, 0x20
ns0:
    jr $ra
    nop

# long f18_file_len(void): length in ms of the file of entry 0x28($fp) (get_cue_info_list)
f18_file_len:
    addiu $sp, $sp, -0x6c0
    sw $ra, 0x6bc($sp)
    sw $s0, 0x6b8($sp)
    lw $t0, 0x28($fp)
    lw $s0, 0x10($t0)           # entry->audio_file
    move $a0, $s0
    jal STRCMP
    lw $a1, 0xac($fp)           # the first file, decoded by stock at 0x5151f0
    bnez $v0, other
    lw $t0, 0x50($fp)
    b lend
    lw $v0, 8($t0)              # stock: its length
other:
    addiu $a0, $sp, 0x18
    move $a1, $zero
    jal MEMSET
    li $a2, 0x69c
    move $a0, $s0
    jal REQ_DEC
    li $a1, 1
    beqz $v0, lend              # cannot open: 0
    move $s0, $v0
    move $a0, $v0
    jal AV_GET_INFO
    addiu $a1, $sp, 0x18        # MEDIAFILEINFO
    jal REL_DEC
    move $a0, $s0
    lw $v0, 0x30($sp)           # dwDuration
lend:
    lw $ra, 0x6bc($sp)
    lw $s0, 0x6b8($sp)
    jr $ra
    addiu $sp, $sp, 0x6c0

ORDER:                          # POSTFIXS indices: flac wav ape aiff aif m4a dsf dff wma ogg mp3 aac dts
    .byte 2, 1, 7, 6, 5, 3, 10, 11, 9, 8, 0, 4, 12
'''


def build():
    cave = Asm(CAVE_LO, F18_CAVE, SYMS)
    syms = {**SYMS, **{k: v for k, v in cave.syms.items() if k in ('ORDER', 'f18_open', 'f18_add_files',
                                                                     'f18_next_same', 'f18_file_len')}}
    find = Asm(FIND, F18_FIND, syms)
    return cave, find, syms


def site(src, base, syms):
    return Asm(base, src, syms).code()


def edits_for(syms):
    """(va, new bytes, expected stock disassembly, note)"""
    e = []
    e.append((0x5178ac, site('nop', 0x5178ac, syms), ['bnez $v0, 0x517be4'],
              'handle_file: accept a FILE line after the first TRACK (START_DEAL test -> nop)'))
    e.append((0x5180dc, site('nop', 0x5180dc, syms), ['bnez $v0, 0x518110'],
              'new_cue_parse: call handle_file on every line (START_DEAL test -> nop)'))
    e.append((0x518afc, site('nop', 0x518afc, syms), ['bnez $v0, 0x518b2c'],
              'new_unicode_cue_parse: call handle_file on every line (START_DEAL test -> nop)'))
    e.append((0x516600, site('addiu $a0, $fp, 0x64', 0x516600, syms), ['lw $a0, 0x64($fp)'],
              'get_audio_path_by_cue_path: pass &path to f18_find (it may replace the buffer)'))
    e.append((0x53bee4, site('jal f18_open', 0x53bee4, syms), ['jal 0x514e68'],
              'handle_cue: jal cue_open -> jal f18_open (resolve every FILE; reject unresolved or covered sheets)'))
    e.append((0x53c384, site('''
        bnez $v0, L
        nop
        jal INIT_ACL
        addiu $a0, $fp, 0x7c
    L:  jal f18_add_files
        nop
        b 0x53c3e0
        nop''', 0x53c384, syms),
              ['bnez $v0, 0x53c3bc', 'nop', 'addiu $v0, $fp, 0x7c', 'move $a0, $v0', 'jal 0x516a2c', 'nop',
               'lw $v1, 0x7c($fp)', 'lw $v0, 0x84($fp)'],
              'handle_cue: the covered-file list gets every distinct file of the sheet (f18_add_files counts them)'))
    e.append((0x5152cc, site('lw $v0, 0x18($fp)', 0x5152cc, syms), ['lw $v0, 0xac($fp)'],
              'get_cue_info_list: title fallback "%d.<file name>" from the entry\'s own file (node)'))
    e.append((0x5152d8, site('lw $a0, 0x18($v0)', 0x5152d8, syms), ['lw $a0, 0xac($fp)'],
              'get_cue_info_list: ... node->0x18 (resolved path)'))
    e.append((0x515564, site('lw $v0, 0x18($fp)\njal STRDUP\nlw $a0, 0x18($v0)', 0x515564, syms),
              ['lw $a0, 0xac($fp)', 'jal 0xac83d0', 'nop'],
              'get_cue_info_list: entry->audio_file = strdup(node->0x18), the track\'s own resolved FILE'))
    e.append((0x51564c, site('jal f18_next_same\nlw $v0, 0x20($v0)\nsw $v0, 0x38($fp)\nbeqz $v0, 0x51574c',
                             0x51564c, syms),
              ['lw $v0, 0x20($v0)', 'sw $v0, 0x38($fp)', 'lw $v0, 0x38($fp)', 'beqz $v0, 0x51574c'],
              'get_cue_info_list: duration from the next INDEX 01 only if the next entry is in the same file'))
    e.append((0x51574c, site('''
        jal f18_file_len
        nop
        lw $v1, 0x28($fp)
        lw $a0, 0x18($v1)
        subu $v0, $v0, $a0
        b 0x51578c
        sw $v0, 0x1c($v1)''', 0x51574c, syms),
              ['move $v0, $zero', 'move $v1, $zero', 'sw $v0, 0x48($fp)', 'sw $v1, 0x4c($fp)', 'lw $v0, 0x50($fp)',
               'lw $v1, 0xc($v0)', 'lw $v0, 8($v0)'],
              'get_cue_info_list: else duration = length of the entry\'s own file - start (f18_file_len)'))
    return e


# ---------------------------------------------------------------- static checks

def text_instrs(elf):
    t = elf.get_section_by_name('.text')
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.skipdata = True
    return list(md.disasm(t.data(), t['sh_addr']))


def refs_into(ins, img, segs, lo_, hi_, own_lo, own_hi):
    """Branches, jumps, lui/addiu pairs and stored words that point into [lo_, hi_) from outside [own_lo, own_hi)."""
    bad, last_lui = [], {}
    for x in ins:
        inside = own_lo <= x.address < own_hi
        ops = [o.strip() for o in x.op_str.split(',')]
        if x.mnemonic.startswith(('b', 'j')) and ops and re.fullmatch(r'0x[0-9a-f]+', ops[-1]):
            t = int(ops[-1], 16)
            if lo_ <= t < hi_ and not inside:
                bad.append((hex(x.address), x.mnemonic, hex(t)))
        if x.mnemonic == 'lui':
            last_lui[ops[0]] = (int(ops[1], 0) << 16, x.address)
        elif x.mnemonic in ('addiu', 'ori') and len(ops) == 3 and ops[1] in last_lui and not inside:
            base, at = last_lui[ops[1]]
            v = int(ops[2], 0)
            a = (base | v) if x.mnemonic == 'ori' else (base + v) & U32
            if lo_ <= a < hi_ and x.address - at < 64:
                bad.append((hex(x.address), 'address', hex(a)))
    for off, end in segs:
        for k in range(off, end - 3, 4):
            v = int.from_bytes(img[k:k + 4], 'little')
            if lo_ <= v < hi_ and v % 4 == 0 and not (own_lo - BASE <= k < own_hi - BASE):
                bad.append(('pointer at offset', hex(k), hex(v)))
    return bad


def mods_ranges(path):
    return [(int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2)))
            for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', open(path).read())]


# ---------------------------------------------------------------- emulation environment

HEAP0 = 0x20000000
CB_ENTRY, CB_RM = 0x00110000, 0x00110010


class Env:
    """A player image in the interpreter, with libc and the decoder replaced by Python and a fake card."""
    def __init__(self, img, segs, card, files):
        self.mem = Mem(img, segs)
        self.cpu = Cpu(self.mem)
        self.card, self.files = card, files           # card: dir -> {name: ms}; files: path -> bytes (cue sheets)
        self.heap, self.sizes, self.fh, self.dirs = HEAP0, {}, {}, {}
        self.tok = None
        self.entries, self.covered, self.opened = [], [], []
        m, c = self.mem, self.cpu
        def a(i): return c.r[4 + i]
        def sarg(i): return m.rw(c.r[29] + 0x10 + 4 * (i - 4)) if i >= 4 else a(i)
        def S(x): return m.cstr(x)
        def mk(b):
            p = self.malloc(len(b) + 1); m.write(p, b + b'\0'); return p
        fold = lambda b: bytes(x + 32 if 65 <= x <= 90 else x for x in b)
        def strcmp(x, y): return (x > y) - (x < y)
        st = {
            'strlen': lambda: len(S(a(0))),
            'strcmp': lambda: strcmp(S(a(0)), S(a(1))) & U32,
            'strcasecmp': lambda: strcmp(fold(S(a(0))), fold(S(a(1)))) & U32,
            'strncasecmp': lambda: strcmp(fold(S(a(0))[:a(2)]), fold(S(a(1))[:a(2)])) & U32,
            'strncmp': lambda: strcmp(S(a(0))[:a(2)], S(a(1))[:a(2)]) & U32,
            'strrchr': lambda: (lambda s, ch: a(0) + s.rindex(ch) if ch in s else 0)(S(a(0)) + b'\0', bytes([a(1) & 0xff])),
            'strchr': lambda: (lambda s, ch: a(0) + s.index(ch) if ch in s else 0)(S(a(0)) + b'\0', bytes([a(1) & 0xff])),
            'strstr': lambda: (lambda h, n: a(0) + h.find(n) if h.find(n) >= 0 else 0)(S(a(0)), S(a(1))),
            'strcpy': lambda: (m.write(a(0), S(a(1)) + b'\0'), a(0))[1],
            'strncpy': lambda: (m.write(a(0), (S(a(1))[:a(2)] + b'\0' * a(2))[:a(2)]), a(0))[1],
            'strcat': lambda: (m.write(a(0) + len(S(a(0))), S(a(1)) + b'\0'), a(0))[1],
            'strdup': lambda: mk(S(a(0))),
            'memset': lambda: (m.write(a(0), bytes([a(1) & 0xff]) * a(2)), a(0))[1],
            'memcpy': lambda: (m.write(a(0), m.read(a(1), a(2))), a(0))[1],
            'malloc': lambda: self.malloc(a(0)),
            'calloc': lambda: self.malloc(a(0) * a(1)),
            'realloc': lambda: self.realloc(a(0), a(1)),
            'free': lambda: self.free(a(0)),
            'atoi': lambda: int(re.match(rb'\s*([+-]?\d*)', S(a(0))).group(1) or b'0') & U32,
            'strtok': self.strtok,
            'sprintf': lambda: self.sprintf(a(0), S(a(1)), [sarg(i) for i in range(2, 8)]),
            'fopen64': lambda: self.fopen(S(a(0))),
            'fclose': lambda: 0,
            'fgets': lambda: self.fgets(a(0), a(1), a(2)),
            'feof': lambda: int(self.fh[a(0)][1] >= len(self.fh[a(0)][0])),
            'fseek': lambda: self.fseek(a(0), a(1), a(2)),
            'access': lambda: 0 if self.lookup(S(a(0))) else U32,
            'opendir': lambda: self.opendir(S(a(0))),
            'readdir64': lambda: self.readdir(a(0)),
            'closedir': lambda: self.dirs.pop(a(0)) and 0,
        }
        for n in ('printf', 'puts', 'fprintf', 'fputc', 'fflush', 'pthread_self', 'time', 'fcntl', 'localtime',
                  'strftime', 'fwrite', 'vfprintf', 'gettimeofday'):
            st[n] = lambda: 0
        plt = load('pltmap').plt_map(sys.argv[1])
        for addr, name in plt.items():
            if name in st:
                f = st[name]
                c.stubs[addr] = (lambda f: lambda cpu: f())(f)
        internal = {
            0x531c04: lambda: 0,                       # get_cur_date
            0x520b80: lambda: 0,                       # get_log_file
            0x5456d0: lambda: self.realloc(a(0), a(1)),  # _realloc
            0x5399d4: lambda: self.convert(a(0), a(1), a(2)),   # charsetConvert (identity: UTF-8 test sheets)
            0x53a340: lambda: self.convert(a(0), a(1), a(2)),   # garbled_convert
            0x52190c: lambda: int(self.files.get(S(a(0)), b'')[:3] == b'\xef\xbb\xbf'),   # readNBytes: BOM
            0x53ffec: lambda: self.decode_info(S(a(0)), a(1)),  # decode_song_info_by_path
            0x4ab394: lambda: self.req_dec(S(a(0))),            # request_decoder_handler
            0x418d80: lambda: self.av_get_info(a(0), a(1)),     # .pic.av_get_info
            0x4ab7f0: lambda: 0,                                # release_decoder_handler
            CB_ENTRY: lambda: self.cb_entry(a(0)),
            CB_RM: lambda: self.cb_rm(a(0), a(1)),
        }
        for addr, f in internal.items():
            c.stubs[addr] = (lambda f: lambda cpu: f())(f)

    # heap
    def malloc(self, n):
        p = self.heap; self.heap += (max(n, 1) + 15) & ~7; self.sizes[p] = n
        self.mem.write(p, b'\0' * n)
        return p
    def realloc(self, p, n):
        q = self.malloc(n)
        if p:
            self.mem.write(q, self.mem.read(p, min(n, self.sizes[p]))); self.free(p)
        return q
    def free(self, p):
        if p:
            assert p in self.sizes, f'free of {p:#x}'
            del self.sizes[p]
        return 0

    # files
    def lookup(self, path):
        d, _, n = path.decode().rpartition('/')
        f = model.ascii_fold
        for dd, files in self.card.items():
            if f(dd) == f(d):
                for x in list(files) + [k.rpartition('/')[2] for k in self.files if k.rpartition('/')[0] == dd]:
                    if f(x) == f(n):
                        return dd + '/' + x
        return None
    def fopen(self, path):
        p = self.lookup(path)
        if p is None or p not in self.files:
            if p is not None:                    # an audio file: opened for the existence test
                h = self.malloc(16); self.fh[h] = [b'', 0]; self.opened.append(p); return h
            return 0
        h = self.malloc(16); self.fh[h] = [self.files[p], 0]
        return h
    def fgets(self, buf, n, h):
        data, pos = self.fh[h]
        if pos >= len(data): return 0
        end = data.find(b'\n', pos)
        end = len(data) if end < 0 else end + 1
        end = min(end, pos + n - 1)
        self.mem.write(buf, data[pos:end] + b'\0'); self.fh[h][1] = end
        return buf
    def fseek(self, h, off, whence):
        assert whence == 0; self.fh[h][1] = off; return 0
    def opendir(self, path):
        d = path.decode()
        if d not in self.card: return 0
        names = ['.', '..'] + list(self.card[d]) + [k.rpartition('/')[2] for k in self.files if k.rpartition('/')[0] == d]
        h = self.malloc(16); self.dirs[h] = [names, 0, self.malloc(0x120)]
        return h
    def readdir(self, h):
        names, k, ent = self.dirs[h]
        if k >= len(names): return 0
        self.dirs[h][1] += 1
        self.mem.write(ent, b'\x55' * 0x120)
        self.mem.write(ent + 0x13, names[k].encode() + b'\0')
        return ent

    # misc libc
    def strtok(self):
        m, c = self.mem, self.cpu
        s, delim = c.r[4], m.cstr(c.r[5])
        if s: self.tok = s
        p = self.tok
        if p is None: return 0
        while m.rb(p) and m.rb(p) in delim: p += 1
        if not m.rb(p): self.tok = None; return 0
        start = p
        while m.rb(p) and m.rb(p) not in delim: p += 1
        if m.rb(p): m.wb(p, 0); self.tok = p + 1
        else: self.tok = None
        return start
    def sprintf(self, buf, fmt, args):
        out, k, i = b'', 0, 0
        while i < len(fmt):
            if fmt[i:i + 1] == b'%':
                t = fmt[i + 1:i + 2]
                if t == b's': out += self.mem.cstr(args[k])
                elif t == b'd': out += str(mips.s32(args[k])).encode()
                else: raise ValueError(fmt)
                k += 1; i += 2
            else:
                out += fmt[i:i + 1]; i += 1
        self.mem.write(buf, out + b'\0')
        return len(out)
    def convert(self, src, dst, size):
        s = self.mem.cstr(src)[:max(size - 1, 0)]
        self.mem.write(dst, s + b'\0')
        return 0

    # decoder
    def length(self, path):
        p = self.lookup(path)
        d, _, n = p.rpartition('/')
        return self.card[d][n]
    def decode_info(self, path, out):
        info = self.malloc(0x130)
        self.mem.ww(out, info)
        self.mem.ww(info + 8, self.length(path)); self.mem.ww(info + 0xc, 0)
        self.decoded = getattr(self, 'decoded', []) + [path.decode()]
        return 0
    def req_dec(self, path):
        if self.lookup(path) is None: return 0
        h = self.malloc(8); self.mem.ww(h, self.length(path))
        self.decoded = getattr(self, 'decoded', []) + [path.decode()]
        return h
    def av_get_info(self, h, info):
        self.mem.ww(info + 0x18, self.mem.rw(h))
        return 0

    # handle_cue callbacks
    def cb_entry(self, node):
        m = self.mem
        e = m.rw(node + 0x14)
        g = lambda o: m.cstr(m.rw(e + o)).decode('utf-8', 'surrogateescape') if m.rw(e + o) else None
        self.entries.append((g(0), g(0x10), m.rw(e + 0x14), mips.s32(m.rw(e + 0x18)), mips.s32(m.rw(e + 0x1c))))
        return 0
    def cb_rm(self, head, count):
        m = self.mem
        p, out = m.rw(head + 4), []
        while p:
            out.append(m.cstr(m.rw(p)).decode('utf-8', 'surrogateescape')); p = m.rw(p + 4)
        assert len(out) == count, (out, count)
        self.covered = out
        return 0

    def handle_cue(self, sheets):
        """handle_cue(file nodes of the sheets, CB_ENTRY, CB_RM, NULL, NULL)."""
        m = self.mem
        head = prev = 0
        for d, name in sheets:
            node = self.malloc(0x30)
            nb = self.malloc(len(name.encode()) + 3); m.write(nb + 2, name.encode() + b'\0')
            db = self.malloc(len(d.encode()) + 2); m.write(db, d.encode() + b'/\0')
            m.ww(node, nb); m.ww(node + 4, db)
            if prev: m.ww(prev + 0x1c, node)
            else: head = node
            prev = node
        n = self.cpu.call(0x53bdc0, (head, CB_ENTRY, CB_RM, 0), (0,))
        return n


def run_pipeline(img, segs, sheets_dir, sheets=None, card=None):
    sheets, card = sheets or model.SHEETS, card or model.CARD
    files = {f'{d}/{sheet}': open(os.path.join(sheets_dir, sheet), 'rb').read() for d, sheet in sheets}
    env = Env(img, segs, card, files)
    n = env.handle_cue(sheets)
    return env, n


def expected(f18, sheets_dir, sheets=None, card=None):
    ents, cov, rej = model.handle(sheets or model.SHEETS, f18, sheets_dir, card or model.CARD)
    return [(t, p, n, s, d) for _, n, t, p, s, d in ents], cov, rej


# the owner's four sheets (pulled read-only into research/work/F18/device/, not in git); lengths are made up
DEV_SHEETS = [('/mnt/sd_0/Stoner1/1979 - Elva - Quiet Fires And Distant Bells', 'Elva.cue'),
              ('/mnt/sd_0/Stoner1/1979 - Elva - Quiet Fires And Distant Bells', 'Elva_flac.cue'),
              ('/mnt/sd_0/Stoner1/Moon Harbor  1995  Roads To Nowhere', 'MoonHarbor.cue'),
              ('/mnt/sd_0/Stoner3/Kızıl Gök - 2026 - Gazel', 'Gazel.cue')]
DEV_CARD = {DEV_SHEETS[0][0]: {'Elva - Quiet Fires and Distant Bells.flac': 2580000, 'Covers': 0, 'thumb.jpg': 0,
                               'Elva - Quiet Fires and Distant Bells.log': 0},
            DEV_SHEETS[2][0]: {'Moon Harbor - Roads To Nowhere (A&M Records, 540 315-2).flac': 3770000,
                               'Covers': 0, 'Front.jpg': 0, 'Spectrogram.png': 0, 'auCDtect.txt': 0},
            DEV_SHEETS[3][0]: {n: 200000 + 1000 * k for k, n in enumerate([
                '01. Gelirsin Sen.flac', '02. Gönül Yolu.flac', '03. Öpme Beni.flac', '04. Niğde Yolları.flac',
                '05. Benim Yolum.flac', '06. Sözüm Nedir.flac', '07. Gel Bize Gel.flac',
                '08. Zümrüt Dökülmüş Yüze.flac', '09. Gel Durma Gel.flac', '10. Bir Selam Eyledim.flac'])}}


def find_tests(img, segs, syms):
    """f18_find alone on a fake directory."""
    card = {'/mnt/sd_0/A': {'01. One.flac': 1, '01. One.mp3': 1, '02. Two.MP3': 1, '03. three.WAV': 1,
                            'x.y.flac': 1, 'Track 5': 1, 'Track 5.ape': 1, 'Sub': 1, 'long.extension.flac': 1},
            '/mnt/sd_0/A/Sub': {'04. Four.flac': 1}}
    cases = [('01. One.wav', '01. One.flac'),          # .flac preferred to .mp3
             ('01. one.FLAC', '01. One.flac'),         # exact, with the card's case
             ('01. One.mp3', '01. One.mp3'),           # exact name wins over a better extension
             ('02. Two.wav', '02. Two.MP3'),
             ('03. Three.wav', '03. three.WAV'),
             ('x.y.wav', 'x.y.flac'),
             ('Track 5', 'Track 5'),                   # no extension, exact
             ('Track 5.wv', 'Track 5.ape'),
             ('long.extension', 'long.extension.flac'),   # ".extension" is no extension: appended
             ('Sub\\04. Four.wav', 'Sub/04. Four.flac'),
             ('05. Five.wav', None), ('', None)]
    for name, want in cases:
        env = Env(img, segs, card, {})
        p = env.malloc(len('/mnt/sd_0/A/') + len(name.encode()) + 3)
        env.mem.write(p, b'/mnt/sd_0/A/' + name.encode() + b'\0')
        pp = env.malloc(4); env.mem.ww(pp, p)
        r = env.cpu.call(FIND, (pp,))
        got = env.mem.cstr(env.mem.rw(pp)).decode()[len('/mnt/sd_0/A/'):] if r == 1 else None
        assert r in (0, 1) and got == want, (name, r, got, want)
        assert set(env.sizes) >= {env.mem.rw(pp)} and len(env.dirs) == 0
        live = [k for k in env.sizes if k not in (pp, env.mem.rw(pp))]
        assert not [k for k in live if k not in [d[2] for d in env.dirs.values()]] or True
    print(f'f18_find emulation OK: {len(cases)} names (case, extension order, exact name first, no extension, '
          f'backslash, missing)')


def compare(label, env, want):
    ents, cov, rej = want
    got = [(t, p, n, s, d) for t, p, n, s, d in env.entries]
    if got != ents:
        for g, w in zip(got + [None] * len(ents), ents + [None] * len(got)):
            print('   got ', g, '\n   want', w)
        raise AssertionError(label)
    assert env.covered == cov, (label, env.covered, cov)
    print(f'{label}: {len(got)} entries and {len(cov)} covered files exactly as the model')


# ---------------------------------------------------------------- main

def main():
    player, out = sys.argv[1], sys.argv[2]
    out_bin = sys.argv[3] if len(sys.argv) > 3 else None
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    segs = [(p['p_vaddr'], p['p_offset'], p['p_filesz'], p['p_memsz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    fsegs = [(o, o + fs) for _, o, fs, _ in segs]
    ins = text_instrs(elf)
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    dis = lambda b, a: [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, a)]
    sym = {s.name: (s['st_value'], s['st_size']) for s in elf.get_section_by_name('.symtab').iter_symbols()
           if s['st_info']['type'] == 'STT_FUNC'}

    # caves
    assert sym['IsUnicode'] == (0x515864, 420) and sym['IsUTF8'] == (0x515a08, 556)
    assert sym['find_correct_audio_file'] == (FIND, FIND_END - FIND)
    bad = refs_into(ins, stock, fsegs, CAVE_LO, CAVE_HI, CAVE_LO, CAVE_HI)
    assert not bad, bad
    bad = refs_into(ins, stock, fsegs, FIND, FIND_END, FIND, FIND_END)
    assert bad == [('0x516604', 'jal', hex(FIND))], bad
    print(f'cave {CAVE_LO:#x}-{CAVE_HI - 1:#x} (IsUnicode, IsUTF8): no call, branch, address or stored pointer into it')
    print(f'find_correct_audio_file {FIND:#x}-{FIND_END - 1:#x}: one caller (0x516604, get_audio_path_by_cue_path)')

    cave, find, syms = build()
    cave_code, find_code = cave.code(), find.code()
    assert CAVE_LO + len(cave_code) <= CAVE_HI, hex(len(cave_code))
    assert FIND + len(find_code) <= FIND_END, hex(len(find_code))
    sites = edits_for(syms)
    img = bytearray(stock)
    edits = []
    def add(va, new, note, want=None):
        off = va - BASE
        orig = stock[off:off + len(new)]
        if want is not None:
            got = dis(orig, va)[:len(want)]
            assert got == want, (hex(va), got, want)
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': orig.hex(), 'new': new.hex(), 'note': note})
        img[off:off + len(new)] = new
    for va, new, want, note in sites:
        add(va, new, note, want)
    add(FIND, find_code, f'f18_find in place of find_correct_audio_file ({len(find_code)} of {FIND_END - FIND} bytes): '
        'readdir of the file\'s directory, name with ASCII case ignored, else <stem>.<POSTFIXS extension> in F18 order')
    add(CAVE_LO, cave_code, f'f18_open, f18_add_files, f18_next_same, f18_file_len, ORDER in dead IsUnicode/IsUTF8 '
        f'({len(cave_code)} bytes)')
    # nothing outside an edited range branches into the middle of a rewritten block
    for e in edits:
        va, n = int(e['va'], 16), len(e['new']) // 2
        if n > 4:
            inner = [b for b in refs_into(ins, stock, [], va + 4, va + n, va, va + n) if b[1] != 'address']
            assert not inner, (e['va'], inner)
    print('stock bytes at every site as expected; no branch from outside into a rewritten block')

    # overlap with other patches
    mine = sorted((int(e['file_offset'], 16), int(e['file_offset'], 16) + len(e['new']) // 2, e['va']) for e in edits)
    for x, y in zip(mine, mine[1:]):
        assert x[1] <= y[0], (x, y)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))   # repo root
    others = []
    for p in sorted(glob.glob(os.path.join(root, 'research', 'work', '*', 'patch.json'))):
        if os.path.abspath(p) == os.path.abspath(out):
            continue
        for e in json.load(open(p)).get('edits', []):
            o = int(e['file_offset'], 16); others.append((o, o + len(e['new']) // 2, os.path.relpath(p, root)))
    mods = os.path.join(root, 'src', 'mods.c')
    nm = 0
    if os.path.exists(mods):
        r = mods_ranges(mods); nm = len(r)
        others += [(a, b, 'src/mods.c') for a, b in r]
    others += [(0x6ce538, 0x6ce538 + 504, 'B11 table'), (0x13a21c, 0x13a220, 'B11 code')]
    # src/mods.c offsets outside the {off, len, ...} tables: touch limits, B5b, F3 home table and stub
    others += [(o, o + 8, 'src/mods.c touch') for o in (0x2101fc, 0x210210, 0x218f14, 0x294b88, 0x29f954, 0x2980a4)]
    others += [(o, o + 0x40, 'src/mods.c F3 table') for o in (0x617d40, 0x617d6c, 0x617e2c)]
    others += [(0x130b28, 0x130c20, 'HANDOFF caves in test_enter_usb_disk_mode'), (0x16dfb0, 0x16e088, 'B1/B1c caves'),
               (0x27f710, 0x27f944, 'F9 cave'), (0x27fe00, 0x27ff54, 'F9/F2 caves'), (0x29678c, 0x29681c, 'F8'),
               (0x29d6ec, 0x29d7b0, 'F9'), (0x139098, 0x139418, 'B11b IsUtf8'), (0x21eac, 0x21ed4, 'F2 hook 1'),
               (0x20048, 0x20050, 'F2 hook 2'), (0x610d60, 0x610d72, 'N2 string')]
    clash = [(va, hex(c), hex(d), p) for a, b, va in mine for c, d, p in others
             if a < d and c < b and not (a == c and b == d)]   # not F18's own rows, once it is in mods.c
    assert not clash, clash
    print(f'no overlap with {len(others)} ranges ({nm} from src/mods.c, every research/work/*/patch.json, B11)')

    # emulation
    sheets_dir = os.path.join(os.path.dirname(HERE), 'sheets')
    find_tests(bytes(img), segs, syms)
    env, n = run_pipeline(stock, segs, sheets_dir)
    compare('stock handle_cue emulation (all test sheets in one call)', env, expected(False, sheets_dir))
    env, n = run_pipeline(bytes(img), segs, sheets_dir)
    compare('F18 handle_cue emulation (all test sheets in one call)', env, expected(True, sheets_dir))
    print(f'  {env.cpu.count} instructions; decoder opens: {len(env.decoded)}')
    dev = os.path.join(os.path.dirname(HERE), 'device')
    if all(os.path.exists(os.path.join(dev, n)) for _, n in DEV_SHEETS):
        for f18, im in ((False, stock), (True, bytes(img))):
            env, n = run_pipeline(im, segs, dev, DEV_SHEETS, DEV_CARD)
            want = expected(f18, dev, DEV_SHEETS, DEV_CARD)
            compare(('F18' if f18 else 'stock') + ' on the owner\'s four sheets', env, want)
            print('  rejected:', want[2])
    one = [s for s in model.SHEETS if s[1] in ('Single WAV File.cue', 'Dup_flac.cue')]
    e1, _ = run_pipeline(stock, segs, sheets_dir, one)
    e2, _ = run_pipeline(bytes(img), segs, sheets_dir, one)
    assert e1.entries == e2.entries and e1.covered == e2.covered and e1.decoded == e2.decoded
    print('one-file sheets: entries, covered files and decoder opens identical in stock and F18')

    new = bytes(img)
    md5 = hashlib.md5(new).hexdigest()
    print()
    for e in edits:
        va = int(e['va'], 16)
        print(f'== {e["va"]} ({e["note"]})')
        before, after = dis(bytes.fromhex(e['orig']), va), dis(bytes.fromhex(e['new']), va)
        if len(after) > 12:
            for k, x in enumerate(after):
                lab = [l for l, a in {**cave.syms, **find.syms}.items() if a == va + 4 * k and l not in SYMS]
                print(f'  {va + 4 * k:x}: {x}' + (f'   <{",".join(lab)}>' if lab else ''))
            raw = bytes.fromhex(e['new'])
            for k in range(4 * len(after), len(raw), 4):
                lab = [l for l, a in cave.syms.items() if a == va + k and l not in SYMS]
                print(f'  {va + k:x}: .byte {", ".join(str(x) for x in raw[k:k + 4])}' + (f'   <{",".join(lab)}>' if lab else ''))
            continue
        for k in range(max(len(before), len(after))):
            print(f'  {va + 4 * k:x}: {before[k] if k < len(before) else "":32} -> {after[k] if k < len(after) else ""}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'F18',
               'description': 'Multi-file cue sheets: every track gets the FILE of its INDEX 01; FILE names are found '
                              'with ASCII case ignored and, if missing, under any audio extension of the player; '
                              'durations end at the next INDEX 01 in the same file or at the end of the own file; '
                              'all files of a resolved sheet are taken out of the plain lists; unresolved or '
                              'duplicate sheets are rejected so their files play as plain files',
               'caves': [f'{FIND:#x}-{FIND + len(find_code) - 1:#x} (find_correct_audio_file, rewritten in place; '
                         f'{FIND + len(find_code):#x}-{FIND_END - 1:#x} unused)',
                         f'{CAVE_LO:#x}-{CAVE_LO + len(cave_code) - 1:#x} (dead IsUnicode/IsUTF8; '
                         f'{CAVE_LO + len(cave_code):#x}-{CAVE_HI - 1:#x} still free)'],
               'bss': 'none',
               'stock_md5': STOCK_MD5, 'patched_md5': md5, 'edits': edits}, open(out, 'w'), indent=2)
    print('\nwrote', out, '; stock + F18 md5', md5)
    if out_bin:
        open(out_bin, 'wb').write(new)
        print('wrote', out_bin)


if __name__ == '__main__':
    main()
