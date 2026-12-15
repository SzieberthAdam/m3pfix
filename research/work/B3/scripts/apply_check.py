"""B3: Custom EQ headroom follows the largest band boost instead of a fixed -12 dB.

Usage (run with python -E -P):

    apply_check.py STOCK OUT                                  # apply research/work/B3/patch.json
    apply_check.py STOCK OUT --emit-patch research/work/B3/patch.json

Stock behaviour: set_virtual_vol (common/util/volumn_tool.c, VA 0x546fe8) calls
set_digital_volume(-12.0) whenever get_eq_config() >= 8 (Custom 1/2/3), whatever the
bands are; deal_pcm_proc then scales every sample by 10^(-12/20) before the EQ.

Edit 1 (set_virtual_vol, 0x547274-0x5472ac, over the "get_eq_config: %d" log block
of the custom branch, which becomes dead code up to 0x547443):
    headroom = (0 <= eq_mode <= 10) ? eq_max(get_eq_gain(eq_mode)) - 12 : 0
    set_digital_volume((float)headroom); goto 0x547444
eq_max (eq_custom_win_1.c, 0x554514) is FiiO's own unused helper: it returns 12 - (largest of
the five used bands 1,3,5,7,9, truncated), or 12 when every band is negative, so the
headroom is minus the largest boost, and 0 dB when nothing is boosted.

Edit 2 (set_eq_mode, 0x4addac-0x4addc0, over the start of the "set eq mode --> %d" log
block): set_virtual_vol(get_virtual_vol()); goto 0x4adf58 (the stock code after both log
writes), so a band change in the Custom editor updates the headroom at once.
No code cave, no other bytes change.
"""
import argparse
import hashlib
import json
import os
import struct
import sys

from capstone import CS_ARCH_MIPS, CS_MODE_LITTLE_ENDIAN, CS_MODE_MIPS32, Cs
from elftools.elf.elffile import ELFFile

HERE = os.path.dirname(os.path.abspath(__file__))
DEF_PATCH = os.path.join(HERE, '..', 'patch.json')
BASE = 0x400000
STOCK_MD5 = 'f52f17c351ec086b91154b490472d198'

SET_VIRTUAL_VOL, SVV_SIZE = 0x546fe8, 1184
SET_EQ_MODE, SEM_SIZE = 0x4add70, 1128
GET_EQ_GAIN = 0x4aeb10
EQ_MAX = 0x554514
SET_DIGITAL_VOLUME = 0x4c5e90
GET_VIRTUAL_VOL = 0x546fb4
EQ_MODE_HI, EQ_MODE_LO = 0xae, -0x4240      # eq_mode @ 0xadbdc0
SVV_RESUME = 0x547444                        # jal get_app_data; store vol; return
SEM_RESUME = 0x4adf58                        # lw $v0, 0x78($fp); range check; config_eq

ZERO, V0, V1, A0, F12 = 0, 2, 3, 4, 12

md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)


def w(x):
    return struct.pack('<I', x & 0xffffffff)


def jal(t): return w(0x0c000000 | ((t >> 2) & 0x03ffffff))
def lui(rt, imm): return w((0x0f << 26) | (rt << 16) | (imm & 0xffff))
def lw(rt, off, base): return w((0x23 << 26) | (base << 21) | (rt << 16) | (off & 0xffff))
def sltiu(rt, rs, imm): return w((0x0b << 26) | (rs << 21) | (rt << 16) | (imm & 0xffff))
def addiu(rt, rs, imm): return w((0x09 << 26) | (rs << 21) | (rt << 16) | (imm & 0xffff))
def addu(rd, rs, rt): return w((rs << 21) | (rt << 16) | (rd << 11) | 0x21)
def mtc1(rt, fs): return w((0x11 << 26) | (0x04 << 21) | (rt << 16) | (fs << 11))
def cvt_s_w(fd, fs): return w((0x11 << 26) | (0x14 << 21) | (fs << 11) | (fd << 6) | 0x20)
def beq(rs, rt, pc, target): return w((0x04 << 26) | (rs << 21) | (rt << 16) | (((target - pc - 4) >> 2) & 0xffff))
NOP = w(0)


def code_svv():
    a = 0x547274
    ins = [
        (lui(V1, EQ_MODE_HI), 'lui $v1, 0xae'),
        (lw(A0, EQ_MODE_LO, V1), 'lw $a0, eq_mode'),
        (sltiu(V0, A0, 11), 'sltiu $v0, $a0, 11  (0 <= eq_mode <= 10)'),
        (None, 'beqz $v0, -> addiu $v0, $v0, -12 (headroom 0)'),
        (addiu(V0, ZERO, 12), 'delay slot: $v0 = 12'),
        (jal(GET_EQ_GAIN), 'jal get_eq_gain  ($v0 = &eq_rate[eq_mode][0])'),
        (NOP, 'delay slot'),
        (jal(EQ_MAX), 'jal eq_max  ($v0 = 12 - largest boost, or 12)'),
        (addu(A0, V0, ZERO), 'delay slot: move $a0, $v0'),
        (addiu(V0, V0, -12), 'addiu $v0, $v0, -12  (headroom in dB, <= 0)'),
        (mtc1(V0, F12), 'mtc1 $v0, $f12'),
        (jal(SET_DIGITAL_VOLUME), 'jal set_digital_volume'),
        (cvt_s_w(F12, F12), 'delay slot: cvt.s.w $f12, $f12'),
        (None, 'b 0x547444 (store vol, return)'),
        (NOP, 'delay slot'),
    ]
    out = []
    for i, (b, note) in enumerate(ins):
        pc = a + 4 * i
        if i == 3:
            b = beq(V0, ZERO, pc, a + 4 * 9)
        if i == 13:
            b = beq(ZERO, ZERO, pc, SVV_RESUME)
        out.append((pc, b, note))
    return out


def code_sem():
    a = 0x4addac
    ins = [
        (jal(GET_VIRTUAL_VOL), 'jal get_virtual_vol'),
        (NOP, 'delay slot'),
        (jal(SET_VIRTUAL_VOL), 'jal set_virtual_vol  (re-applies the custom EQ headroom)'),
        (addu(A0, V0, ZERO), 'delay slot: move $a0, $v0'),
        (None, 'b 0x4adf58 (skip the log block, go on to config_eq)'),
        (NOP, 'delay slot'),
    ]
    out = []
    for i, (b, note) in enumerate(ins):
        pc = a + 4 * i
        if i == 4:
            b = beq(ZERO, ZERO, pc, SEM_RESUME)
        out.append((pc, b, note))
    return out


def built_in_edits(data):
    edits = []
    for pc, b, note in code_svv() + code_sem():
        off = pc - BASE
        edits.append({'va': hex(pc), 'file_offset': hex(off), 'orig': data[off:off + 4].hex(),
                      'new': b.hex(), 'note': note})
    return edits


def load_syms(path):
    syms = {}
    with open(path, 'rb') as f:
        st = ELFFile(f).get_section_by_name('.symtab')
        for s in st.iter_symbols():
            if s['st_info']['type'] == 'STT_FUNC' and s['st_value']:
                syms.setdefault(s['st_value'], s.name)
    return syms


def listing(data, va, size, syms, marks):
    off = va - BASE
    for i in md.disasm(bytes(data[off:off + size]), va):
        ann = ''
        if i.mnemonic in ('jal', 'j'):
            ann = '; ' + syms.get(int(i.op_str, 16), '?')
        print('  %s %x: %-8s %-28s %s' % ('*' if i.address in marks else ' ', i.address, i.mnemonic, i.op_str, ann))


def check_branches_into(data, func, size, lo, hi, allowed_from):
    """No branch/jump of the function may land inside [lo, hi) except from [allowed_from]."""
    off = func - BASE
    bad = []
    for i in md.disasm(bytes(data[off:off + size]), func):
        if i.mnemonic.startswith('b') or i.mnemonic == 'j':
            t = int(i.op_str.split(',')[-1].strip(), 16)
            if lo <= t < hi and not (allowed_from[0] <= i.address < allowed_from[1]):
                bad.append((hex(i.address), hex(t)))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stock')
    ap.add_argument('out')
    ap.add_argument('--emit-patch')
    a = ap.parse_args()
    data = bytearray(open(a.stock, 'rb').read())
    md5 = hashlib.md5(data).hexdigest()
    if md5 != STOCK_MD5:
        sys.exit('ERROR: stock md5 %s != %s' % (md5, STOCK_MD5))
    syms = load_syms(a.stock)
    # the overwritten blocks are only entered from their own start
    b1 = check_branches_into(data, SET_VIRTUAL_VOL, SVV_SIZE, 0x547278, 0x547444, (0x547274, 0x547444))
    b2 = check_branches_into(data, SET_EQ_MODE, SEM_SIZE, 0x4addb0, 0x4adf58, (0x4addac, 0x4adf58))
    if b1 or b2:
        sys.exit('ERROR: branches into the replaced blocks: %s %s' % (b1, b2))
    if a.emit_patch:
        edits = built_in_edits(data)
    else:
        edits = json.load(open(DEF_PATCH))['edits']
    marks = {int(e['va'], 16) for e in edits}
    print('== before')
    listing(data, 0x547260, 0x5c, syms, marks)
    listing(data, 0x4adda0, 0x28, syms, marks)
    for e in edits:
        off = int(e['file_offset'], 16)
        o, n = bytes.fromhex(e['orig']), bytes.fromhex(e['new'])
        if bytes(data[off:off + len(o)]) != o:
            sys.exit('ERROR: orig mismatch at %s' % e['va'])
        data[off:off + len(n)] = n
    print('== after')
    listing(data, 0x547260, 0x5c, syms, marks)
    listing(data, 0x4adda0, 0x28, syms, marks)
    print('  ... resume at 0x547444:')
    listing(data, 0x547444, 0x10, syms, set())
    print('  ... resume at 0x4adf58:')
    listing(data, 0x4adf58, 0x10, syms, set())
    pmd5 = hashlib.md5(data).hexdigest()
    open(a.out, 'wb').write(data)
    print('patched md5', pmd5)
    if a.emit_patch:
        spec = {'target': 'usr/project/bin/player', 'id': 'B3',
                'description': 'Custom EQ: digital headroom = minus the largest band boost (FiiO eq_max) instead of a fixed -12 dB; recomputed on every EQ change',
                'stock_md5': STOCK_MD5, 'patched_md5': pmd5, 'edits': edits}
        with open(a.emit_patch, 'w', newline='\n') as f:
            json.dump(spec, f, indent=2)
            f.write('\n')
        print('wrote', a.emit_patch)


main()
