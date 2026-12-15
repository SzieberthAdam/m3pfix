"""Build F21 "No delete on the player" (FW1.1.1 player): no way to delete files from the card in the player's UI.

Usage: python -E -P gen_no_delete.py <stock player> <out patch.json> [<out patched player>]

Findings (research/investigations/F21.md; scripts delcalls.py, sysargs.py, vtables.py, callees.py, jalr_off.py):
every file removal of the player is remove_song (remove(), or the ".bk" rename of an internal song), the
`rm "%s" -rf` of sds_do_delete, or mkfs.fat of the card (two format windows).  The user reaches them through:
  - the mark-mode window (data_set_action_win.c action_click, delete button) of the file browser (ds+0x10 =
    sds_do_delete) and of the M3U window (ds+0x10 = m3u_set_do_delete, which deletes the listed songs' files);
  - the Now Playing menu (play_menu_view.c), the playing control view (playing_control_2sec_view.c) and the key menu
    (play_menu.c): delete the playing file (stock refuses only cue and ISO songs, with "File deletion failed");
  - Settings "Storage formatting" (format_win.c) and the sd_format.c dialog.
The deletion itself is blocked (edits 1-5, in place):
  1. 0x5e779c  create_storage_song_data_set: `sw v1,0x10(v0)` -> `sw zero,0x10(v0)` (no do_delete).
  2. 0x5e197c  create_m3u_data_set: the same.
  3. 0x5bb7c0  action_click, delete with no do_delete and marked rows (stock: logs "do_delete not implement" and does
     nothing): the log block becomes show_def_msg_dlg(get_text("listopration", "pitch_rm_failed")) = "Files deletion
     failed", without a confirmation dialog.
  4. 0x591f1c / 0x596ea4 / 0x58fb98  the three Now Playing deletes: the "not a cue or ISO song" branch -> nop, so
     every song takes the stock cue/ISO refusal ("File deletion failed"), without a confirmation dialog.
  5. 0x51e760  remove_song: `jr ra; addiu v0,zero,-1` (safety net: every caller treats non-zero as "deletion failed").
The controls that delete files are not shown and cannot be tapped (edits 6-9; code cave and emulation in ui.py):
  6. 0x5bacf0  show_data_set_action_win: the unmark-all button's `jal insert_gv` -> `jal f21_bar` (cave): a data set
     without do_delete (file browser and M3U with F21, albums, artists) gets no delete button (+0x9c = 0: not laid
     out, not drawn, not hit by a tap) and its other buttons share the bar (113, 113, 114 px instead of 85 each).
  7. 0x5918e4  create_play_menu_view: the fourth item ("Delete") is not created (`b` over its block);
     0x591b48  the first item's top margin 439 -> 516 and 0x592ad8 play_menu_click's "outside" limit 439 -> 516;
     0x591cdc  pmv_on_draw: `jal FillBoxWithBitmap` -> `jal f21_menu_bg` (cave): the menu bitmap 77 px lower, the
     dimming above it extended, so the menu has three items in a panel 77 px shorter.
  8. 0x5965c0  playing_control_2sec_view.c add_child: the delete button (8) is created hidden (`sw zero,0x9c(v0)`);
     0xa16d68  control_2sec_on_layout's jump table: the track info button (0x10) takes the delete button's place at
     the bottom left, so the row is info ... EQ without a hole.
  9. 0x58db08 / 0x58ee80  play_menu.c key menu: 6 items -> 5 (delete was the last), "down" stops at the fifth.
Formatting the card (Settings "Storage formatting", the sd_format.c dialog) stays as stock.
"""
import glob, hashlib, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, '..', '..', 'F19', 'scripts'))
sys.path.insert(0, here)
import gen_cue_folder as g                                   # the MIPS emulator and helpers of F19
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile

BASE, STOCK_MD5 = g.BASE, g.STOCK_MD5
le, hi, lo, R = g.le, g.hi, g.lo, g.R

SDS_DO_DELETE, M3U_DO_DELETE = 0x5eb614, 0x5e371c
CREATE_SDS, CREATE_M3U = 0x5e76f8, 0x5e1890
E_SDS, E_M3U = 0x5e779c, 0x5e197c
ACTION_CLICK, E_ACT, ACT_DONE = 0x5bafa4, 0x5bb7c0, 0x5bc144
GET_TEXT, SHOW_MSG, SHOW_SELECT = 0x51fad0, 0x5f53b8, 0x5ef7bc
LISTOPRATION, PITCH_RM_FAILED = 0xa18da0, 0xa18f54
E_PM, E_CV, E_KM = 0x591f1c, 0x596ea4, 0x58fb98               # play_menu_view.c, playing_control_2sec_view.c, play_menu.c
SS_FORMAT_DLG, SDF_HANDLER, START_FORMAT, DISMISS = 0x56dba4, 0x5f848c, 0x5f7da8, 0x42c18c
REMOVE_SONG = 0x51e760
COMFIRN_DELETE, COMFIRN_DELETE_FILE_PM, COMFIRN_DELETE_FILE_CV = 0x5bcd7c, 0x59263c, 0x597188
REMOVE_SONG_CONFIRM, SS_FORMAT_CONFIRM = 0x58fe98, 0x56dc48
import ui
RES = os.path.normpath(os.path.join(here, '..', '..', '..', '..', 'firmware', 'rootfs', 'out', 'usr', 'project', 'res'))
RES_THEME, RES_EN = os.path.join(RES, 'theme', 'theme1'), os.path.join(RES, 'language', 'en')


def cstr(img, va):
    o = va - BASE
    return img[o:img.index(b'\0', o)].decode('latin-1')


class UiWorld(g.ActionWorld):
    """The file browser data set (real code) plus the dialogs and texts the delete paths use, recorded."""
    def __init__(self, img):
        super().__init__(img, {})
        c, m, st = self.c, self.c.m, self.c.stubs
        A = lambda k: c.r[4 + k]
        self.shown = []
        st[GET_TEXT] = lambda c: c.strdup(m.cstr(A(0)) + '/' + m.cstr(A(1)))
        st[SHOW_MSG] = lambda c: self.shown.append(('msg', m.cstr(A(0)))) or 0
        st[SHOW_SELECT] = lambda c: self.shown.append(('select', m.cstr(A(0)), m.r32(c.r[29] + 0x10), A(2))) or 0
        st[0x5f9d94] = lambda c: self.shown.append(('select_dialog', m.cstr(A(0)), A(3))) or 0   # show_select_dialog
        st[0x5f4904] = lambda c: self.shown.append(('block_msg', m.cstr(A(3)))) or 0       # show_block_control_msg_dlg
        for a in (0x4edff4, 0x4fc314, 0x4fc050, 0x4ee248, 0x5a1a58):  # theme message helpers, playing_view_show_menu
            st[a] = lambda c: 0
        st[START_FORMAT] = lambda c: self.shown.append(('start_format',)) or 0
        st[DISMISS] = lambda c: self.shown.append(('dismiss',)) or 0
        st[0xac7c30] = lambda c: self.shown.append(('remove()', m.cstr(A(0)))) or 0       # remove
        st[0xac70e0] = lambda c: self.shown.append(('rename()', m.cstr(A(0)))) or 0       # rename
        st[0x51eff4] = lambda c: 0                                  # is_inner_song

    def run_from(self, pc, stops, frame):
        """Run a stretch of a function with $fp = $sp = a prepared frame (dict offset -> word)."""
        c, m = self.c, self.c.m
        FPV = 0x7fd00000
        for off, v in frame.items(): m.w32(FPV + off, v)
        saved = list(c.r)
        c.r[29] = c.r[30] = FPV; c.r[31] = 0
        end = c.run(pc, stop=stops)
        c.r[:] = saved
        return end


def emulate(stock, img, tag=''):
    out = {}
    for name, image in (('stock', stock), ('F21', img)):
        res = {}
        # 1-2: the data sets' do_delete
        w = UiWorld(image)
        D = '/mnt/sd_0/Albums/'
        ds, data = w.open(D, d=D, dirs=['Bonus'], m3us=[], files=['a.flac', 'b.mp3'], cues=[])
        res['sds+0x10'] = w.c.m.r32(ds + 0x10)
        ds2 = w.c.call(CREATE_M3U, 0)
        res['m3u+0x10'] = w.c.m.r32(ds2 + 0x10)
        # 3: the mark-mode delete button (action_click case 3) with two rows marked, and with none
        win, vg, view = w.c.alloc(0x10), w.c.alloc(0x10), w.c.alloc(0x100)
        w.c.m.w32(win, vg)
        w.c.stubs[0x47226c] = lambda c: win                         # find_win_by_id(0x59)
        w.c.stubs[0x610278] = lambda c: vg                          # search_view_group_by_id
        w.c.stubs[0x69d150] = lambda c: ds                          # fslv_get_data_set
        w.c.m.w32(view + 0x84, 3)                                   # the delete button (jump table entry 3)
        for marks in ((1, 2), ()):
            w.c.call(g.DATA_MARK_ALL, ds, 0); w.mark(ds, marks)
            w.shown = []
            assert w.c.call(ACTION_CLICK, view, 0, 0) == 1
            res[f'action delete {len(marks)} marked'] = w.shown
        # 4: the three Now Playing deletes, a plain song and a cue song
        for cue in (0, 1):
            song = w.c.alloc(0x400)
            w.c.m.w32(song + 0x14c, cue); w.c.m.w32(song + 0x124, cue)
            menu = w.c.alloc(0x400)
            w.c.m.w32(menu + 0x388, song)
            w.shown = []
            w.run_from(0x591f04, (0x59217c,), {0x38: song})
            res[f'play menu cue={cue}'] = w.shown
            w.shown = []
            w.run_from(0x596e8c, (0x597118,), {0x38: song})
            res[f'control view cue={cue}'] = w.shown
            w.shown = []
            w.run_from(0x58fb78, (0x58fe58, 0x58fe60), {0x88: menu})
            res[f'key menu cue={cue}'] = w.shown
        # 5: Settings "Storage formatting"
        w.shown = []
        w.c.call(SS_FORMAT_DLG)
        res['format setting'] = w.shown
        # 6: sd_format.c dialog: OK key (0x1c) with "format" chosen (+0xe0 = 1) and with "cancel" chosen
        for choice in (1, 0):
            dlg, obj = w.c.alloc(0x40), w.c.alloc(0x100)
            w.c.m.w32(dlg, obj); w.c.m.wb(obj + 0xe0, choice); w.c.m.w32(obj + 0xe4, 0)
            w.shown = []
            w.c.call(SDF_HANDLER, dlg, 0x10, 0x1c, 0)
            res[f'sd_format dialog choice={choice}'] = w.shown
        # 7: remove_song
        w.shown = []
        v = w.c.call(REMOVE_SONG, w.c.strdup(D + 'a.flac'))
        res['remove_song'] = (v - (1 << 32) if v & 0x80000000 else v, w.shown)
        out[name] = res
    s, f = out['stock'], out['F21']
    sel = lambda cb: [x for x in cb if x[0] in ('select', 'select_dialog')]
    # stock: the confirmations that lead to deletion
    assert s['sds+0x10'] == SDS_DO_DELETE and s['m3u+0x10'] == M3U_DO_DELETE
    assert sel(s['action delete 2 marked']) and sel(s['action delete 2 marked'])[0][2] == COMFIRN_DELETE, s
    assert s['play menu cue=0'][0][:3] == ('select', 'songoperation/is_del_file', COMFIRN_DELETE_FILE_PM)
    assert s['control view cue=0'][0][:3] == ('select', 'songoperation/is_del_file', COMFIRN_DELETE_FILE_CV)
    assert s['key menu cue=0'][0] == ('select_dialog', 'playmenu/is_delete_file', REMOVE_SONG_CONFIRM)
    assert s['format setting'] == [('select', 'formate/is_format', SS_FORMAT_CONFIRM, 0x56dcc4)], s['format setting']
    assert s['sd_format dialog choice=1'] == [('start_format',)]
    assert s['remove_song'] == (0, [('remove()', '/mnt/sd_0/Albums/a.flac')])
    # F21: no confirmation, an existing message instead; nothing removed
    assert f['sds+0x10'] == 0 and f['m3u+0x10'] == 0
    assert f['action delete 2 marked'] == [('msg', 'listopration/pitch_rm_failed')], f['action delete 2 marked']
    assert f['action delete 0 marked'] == s['action delete 0 marked'] == []
    for k in ('play menu', 'control view'):
        assert f[f'{k} cue=0'] == f[f'{k} cue=1'] == s[f'{k} cue=1'] == [('msg', 'songoperation/del_failed')], (k, f)
    assert f['key menu cue=0'] == f['key menu cue=1'] == s['key menu cue=1'] == [('block_msg', 'playmenu/delete_failed')]
    # formatting the card stays as stock
    assert f['format setting'] == s['format setting'], f['format setting']
    assert f['sd_format dialog choice=1'] == s['sd_format dialog choice=1'] and \
        f['sd_format dialog choice=0'] == s['sd_format dialog choice=0']
    assert f['remove_song'] == (-1, [])
    for k in s:
        print(f'{tag}  {k:28} stock: {s[k]}\n{tag}  {"":28} F21:   {f[k]}')
    # the controls themselves (action bar, Now Playing menu, playing control view, key menu)
    out['controls'] = ui.emulate_controls(UiWorld, stock, img, RES_THEME, tag)
    from PIL import Image
    print(tag, ui.check_menu_picture(Image.open(os.path.join(RES_THEME, 'playing', 'play_menu_bg.png')).convert('RGBA'),
                                     out['controls']))
    return out


def main():
    player, outp = sys.argv[1], sys.argv[2]
    out_bin = sys.argv[3] if len(sys.argv) > 3 else None
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    ins = g.text_instrs(elf)
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    dis = lambda b, a: [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, a)]
    D = lambda va, n: dis(stock[va - BASE:va + n - BASE], va)

    # stock bytes and context at every site
    assert D(E_SDS - 8, 12) == ['lui $v1, 0x5f', 'addiu $v1, $v1, -0x49ec', 'sw $v1, 0x10($v0)']
    assert (0x5f << 16) - 0x49ec == SDS_DO_DELETE
    assert D(E_M3U - 8, 12) == ['lui $v1, 0x5e', 'addiu $v1, $v1, 0x371c', 'sw $v1, 0x10($v0)']
    assert D(0x5bb704, 0x1c) == ['lw $a0, 0x40($fp)', 'jal 0x69b8a8', 'nop', 'sw $v0, 0x44($fp)', 'lw $v0, 0x40($fp)',
                                 'lw $v0, 0x10($v0)', 'beqz $v0, 0x5bb7b4']
    assert D(0x5bb7b4, 0x10) == ['lw $v0, 0x44($fp)', 'blez $v0, 0x5bb97c', 'nop', 'jal 0x531c04']
    assert D(ACT_DONE, 0x14) == ['nop', 'b 0x5bc154', 'nop', 'nop', 'addiu $v0, $zero, 1']
    assert cstr(stock, LISTOPRATION) == 'listopration' and cstr(stock, PITCH_RM_FAILED) == 'pitch_rm_failed'
    t = 0xa18ebc - BASE                                           # action_click's jump table: entry 3 = delete
    assert int.from_bytes(stock[t + 12:t + 16], 'little') == 0x5bb704
    assert D(E_PM - 0x18, 0x1c) == ['lw $v0, 0x38($fp)', 'lw $v0, 0x14c($v0)', 'bnez $v0, 0x591f24', 'nop',
                                    'lw $v0, 0x38($fp)', 'lw $v0, 0x150($v0)', 'beqz $v0, 0x592104']
    assert D(E_CV - 0x18, 0x1c) == ['lw $v0, 0x38($fp)', 'lw $v0, 0x124($v0)', 'bnez $v0, 0x596eac', 'nop',
                                    'lw $v0, 0x38($fp)', 'lw $v0, 0x128($v0)', 'beqz $v0, 0x59708c']
    assert D(E_KM - 0x20, 0x24)[-3:] == ['lw $v0, 0x388($v0)', 'lw $v0, 0x128($v0)', 'beqz $v0, 0x58fdb8']
    for site in (E_PM, E_CV, E_KM):
        assert D(site + 4, 4) == ['nop']
    assert D(REMOVE_SONG, 8) == ['addiu $sp, $sp, -0x80', 'sw $ra, 0x7c($sp)']
    # remove_song's callers all treat a non-zero result as failure
    for site, want in ((0x58ff04, 'bnez $v0, 0x590094'), (0x5926c8, 'bnez $v0, 0x592810'),
                       (0x59720c, None), (0x5e3da4, 'bnez $v0, 0x5e3ddc')):
        after = D(site + 8, 4)[0]
        assert want is None or after == want, (hex(site), after)
    assert D(0x5eb9f0, 0x18)[2:5] == ['sw $v0, 0x54($fp)', 'lw $v0, 0x54($fp)', 'bnez $v0, 0x5ebba0']
    callers = [x.address for x in ins if x.mnemonic == 'jal' and int(x.op_str, 16) == REMOVE_SONG]
    assert callers == [0x58ff04, 0x5926c8, 0x59720c, 0x5e3da4, 0x5eb9f0], [hex(a) for a in callers]
    # sds_do_delete and m3u_set_do_delete are reached only through the pointers F21 stops storing
    refs = {}
    last = {}
    for x in ins:
        ops = [o.strip() for o in x.op_str.split(',')]
        if x.mnemonic == 'lui': last[ops[0]] = (int(ops[1], 0) << 16, x.address)
        elif x.mnemonic == 'addiu' and len(ops) == 3 and ops[1] in last:
            v = (last[ops[1]][0] + int(ops[2], 0)) & 0xffffffff
            if v in (SDS_DO_DELETE, M3U_DO_DELETE): refs.setdefault(v, []).append(x.address)
        if x.mnemonic in ('jal', 'j', 'b', 'bal') and ops and re.fullmatch(r'0x[0-9a-f]+', ops[-1]) and \
                int(ops[-1], 16) in (SDS_DO_DELETE, M3U_DO_DELETE):
            refs.setdefault(int(ops[-1], 16), []).append(('call', x.address))
    assert refs == {SDS_DO_DELETE: [0x5e7798], M3U_DO_DELETE: [0x5e1978]}, refs
    segs = [(p_['p_offset'], p_['p_offset'] + p_['p_filesz']) for p_ in elf.iter_segments() if p_['p_type'] == 'PT_LOAD']
    for a_, b_ in segs:                    # the loaded image (the symbol table outside it names them, harmlessly)
        for k in range(a_, b_ - 3, 4):
            assert int.from_bytes(stock[k:k + 4], 'little') not in (SDS_DO_DELETE, M3U_DO_DELETE), hex(k)
    # the controls' sites
    W32 = lambda va: int.from_bytes(stock[va - BASE:va - BASE + 4], 'little')
    assert D(0x5ba974, 4) == ['sw $a0, 0x70($fp)']                             # show_data_set_action_win: ds
    for va, off in ((0x5bab00, 0x34), (0x5bab70, 0x38), (0x5babe0, 0x3c), (0x5bac50, 0x40), (0x5bacc0, 0x44)):
        assert D(va, 4) == [f'sw $v0, {off:#x}($fp)'], hex(va)                 # the five buttons' frame slots
    assert [D(va, 4)[0] for va in (0x5bab08, 0x5bab78, 0x5babe8, 0x5bac58, 0x5bacc8)] == \
        [f'addiu $v1, $zero, {k}' for k in (1, 2, 3, 4, 5)]
    assert D(0x5bacd4, 4) == ['sw $zero, 0x9c($v0)']                           # unmark all starts hidden
    assert D(ui.E_BAR - 4, 0xc) == ['lw $a1, 0x44($fp)', 'jal 0x60f56c', 'nop']
    assert D(0x5babb4, 0x10) == ['addiu $v1, $zero, 0x55', 'sw $v1, 0x10($sp)', 'addiu $v1, $zero, 0x44',
                              'sw $v1, 0x14($sp)']                                # 85 x 68 buttons
    assert D(0x5baaa4, 0x10) == ['addiu $a0, $zero, 0x154', 'addiu $a1, $zero, 0x44', 'addiu $a2, $zero, 1',
                                 'addiu $a3, $zero, 0x10']                        # the bar: 340 x 68, horizontal
    assert D(ui.E_PMV_ITEM4, 0x34) == ['addiu $a0, $zero, 4', 'jal 0x5919ac', 'nop', 'addiu $v1, $zero, 2',
                                       'sw $v1, 0x10($sp)', 'addiu $v1, $zero, 4', 'sw $v1, 0x14($sp)',
                                       'lw $a0, 0x20($fp)', 'move $a1, $v0', 'addiu $a2, $zero, 2',
                                       'addiu $a3, $zero, 3', 'jal 0x691ebc', 'nop']
    assert D(ui.PMV_AFTER_ITEMS, 8) == ['addiu $a0, $zero, 1', 'addiu $a1, $zero, 0x160']
    assert D(ui.E_PMV_MARGIN - 0xc, 0x10) == ['bne $v1, $v0, 0x591b50', 'nop', 'lw $v0, 0x1c($fp)',
                                              'addiu $v1, $zero, 0x1b7']
    assert D(0x591cc4, 0x24) == ['sw $a1, 0x10($sp)', 'sw $a0, 0x14($sp)', 'move $a0, $v1', 'move $a1, $zero',
                                 'move $a2, $zero', 'move $a3, $v0', 'jal 0xac7df0', 'nop', 'lw $v0, 0x30($fp)']
    assert D(ui.E_PMV_CLICK - 4, 0xc) == ['lw $v0, 0x28($fp)', 'slti $v0, $v0, 0x1b7', 'beqz $v0, 0x592afc']
    assert D(0x5965b4, 0x28) == ['lw $v0, 0x34($fp)', 'addiu $v1, $zero, 8', 'sw $v1, 0x84($v0)', 'lw $v0, 0x34($fp)',
                                 'lui $v1, 0x59', 'addiu $v1, $v1, 0x6db8', 'sw $v1, 0x58($v0)', 'lw $a0, 0x58($fp)',
                                 'lw $a1, 0x34($fp)', 'jal 0x60f56c']
    assert D(0x596898, 0x10) == ['sll $v1, $v0, 2', 'lui $v0, 0xa1', 'addiu $v0, $v0, 0x6d28', 'addu $v0, $v1, $v0']
    assert W32(ui.CV_TABLE + 4 * 8) == ui.CV_BOTTOM_LEFT and W32(ui.E_CV_TABLE) == ui.CV_BOTTOM_CENTRE
    assert W32(ui.CV_TABLE + 4 * 0x20) == 0x596adc
    assert D(ui.E_KM_LOOP - 4, 0xc) == ['lw $v0, 0x3c($fp)', 'slti $v0, $v0, 6', 'bnez $v0, 0x58dabc']
    assert D(ui.E_KM_DOWN - 8, 0xc) == ['lw $v0, 0x18($fp)', 'lw $v0, 0x380($v0)', 'slti $v0, $v0, 5']
    assert W32(0xa166c0 + 4 * 5) == 0x58fb78 and E_KM in range(0x58fb78, 0x58fbc0)   # key menu index 5 = delete
    # the cave: show_relative_layout_test, never called, its address never loaded or stored
    syms = {s_.name: (s_['st_value'], s_['st_size']) for s_ in elf.get_section_by_name('.symtab').iter_symbols()}
    assert syms['show_relative_layout_test'] == (ui.CAVE[0], ui.CAVE[1] - ui.CAVE[0])
    segs = [(p_['p_offset'], p_['p_offset'] + p_['p_filesz']) for p_ in elf.iter_segments() if p_['p_type'] == 'PT_LOAD']
    g.check_dead(stock, ins, segs, ui.CAVE[0], ui.CAVE[1], {ui.CAVE[0]})
    refs3 = [x.address for x in ins if x.mnemonic in ('lui', 'addiu', 'ori') and '0x6d28' in x.op_str]
    assert refs3 == [0x5968a0], refs3                                            # the jump table's only user
    print('stock bytes at every site as expected; sds_do_delete and m3u_set_do_delete are reached only through the '
          'two stored pointers (no call, no other address load, no pointer in the file); remove_song has five callers, '
          'all treat non-zero as failure')

    edits, new = [], bytearray(stock)
    def add(va, b, note):
        off = va - BASE
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': stock[off:off + len(b)].hex(), 'new': b.hex(),
                      'note': note})
        new[off:off + len(b)] = b
    I = lambda op, rs, rt, imm: le(op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff))
    J = lambda op, t: le(op << 26 | (t >> 2) & 0x03ffffff)
    NOP = le(0)
    add(E_SDS, I(0x2b, 'v0', 'zero', 0x10), 'create_storage_song_data_set: `sw v1,0x10(v0)` -> `sw zero,0x10(v0)` '
        '(the file browser has no do_delete: the mark-mode delete button deletes nothing)')
    add(E_M3U, I(0x2b, 'v0', 'zero', 0x10), 'create_m3u_data_set: `sw v1,0x10(v0)` -> `sw zero,0x10(v0)` (the M3U '
        'window\'s delete, which deleted the listed songs\' files, does nothing)')
    a = g.Asm(E_ACT)
    a.la('a0', LISTOPRATION); a.la('a1', PITCH_RM_FAILED)
    a.jal(GET_TEXT); a.nop()
    a.jal(SHOW_MSG); a.move('a0', 'v0')
    a.w.append(0x10000000 | ((ACT_DONE - (E_ACT + 4 * len(a.w) + 4)) >> 2) & 0xffff); a.nop()   # b ACT_DONE
    blk = a.code()
    add(E_ACT, blk, 'action_click, delete without do_delete and with marked rows: the "do_delete not implement" log '
        'block -> show_def_msg_dlg(get_text("listopration", "pitch_rm_failed")) ("Files deletion failed"), then the '
        'stock exit')
    add(E_PM, NOP, 'play_menu_view.c item_on_click, Delete: `beqz v0` (not a cue or ISO song) -> nop: the stock '
        'refusal "File deletion failed" for every song, no confirmation')
    add(E_CV, NOP, 'playing_control_2sec_view.c btn_on_clicked, delete: the same')
    add(E_KM, NOP, 'play_menu.c enter_key_handler, delete: the same (key menu; its message is playmenu/delete_failed)')
    add(REMOVE_SONG, le(0x03e00008) + I(9, 'zero', 'v0', -1), 'remove_song: `jr ra; addiu v0,zero,-1` (safety net: '
        'no file is removed or renamed; every caller reports "deletion failed")')
    # the controls disappear
    cave, lab = ui.gen_cave()
    F21_BAR, F21_MENU_BG = lab['f21_bar'], lab['f21_menu_bg']
    add(ui.E_KM_LOOP, I(0xa, 'v0', 'v0', 5), 'play_menu.c show_menu_win: `slti v0,v0,6` -> 5: the key menu has five '
        'items, the sixth (delete) is not built')
    add(ui.E_KM_DOWN, I(0xa, 'v0', 'v0', 4), 'play_menu.c menu_msg_handler: "down" stops at the fifth item '
        '(`slti v0,v0,5` -> 4)')
    add(ui.E_PMV_ITEM4, I(4, 'zero', 'zero', (ui.PMV_AFTER_ITEMS - (ui.E_PMV_ITEM4 + 4)) >> 2) + NOP,
        'create_play_menu_view: `addiu a0,zero,4; jal new_menu_item` -> `b 0x591918; nop`: the fourth item '
        '("Delete") is neither created nor added; the menu has three items')
    add(ui.E_PMV_MARGIN, I(9, 'zero', 'v1', ui.ITEM1_TOP + ui.ITEM_H), 'new_menu_item: the first item\'s top margin '
        '0x1b7 -> 0x204 (one item lower, so the three items end where the four ended)')
    add(ui.E_PMV_DRAW, J(3, F21_MENU_BG), 'pmv_on_draw: `jal FillBoxWithBitmap` -> `jal f21_menu_bg` (cave): the '
        'menu bitmap drawn 77 px lower with the dimming above extended (three-item panel)')
    add(ui.E_PMV_CLICK, I(0xa, 'v0', 'v0', ui.ITEM1_TOP + ui.ITEM_H), 'play_menu_click: a tap above y 0x204 (was '
        '0x1b7) closes the menu, as a tap on the dimmed area did')
    add(ui.E_CV_HIDE, I(0x2b, 'v0', 'zero', 0x9c), 'playing_control_2sec_view.c add_child: `lw v0,0x34(fp)` -> `sw '
        'zero,0x9c(v0)` (v0 is already the delete button): the delete button is created hidden (not laid out, not '
        'drawn, not hit by a tap)')
    add(ui.E_BAR, J(3, F21_BAR), 'show_data_set_action_win: the unmark-all button\'s `jal insert_gv` -> `jal '
        'f21_bar` (cave): no delete button for a data set without do_delete, the other buttons 113/113/114 px wide')
    add(ui.E_CV_TABLE, le(ui.CV_BOTTOM_LEFT), 'control_2sec_on_layout jump table, entry 0x10 (track info button): '
        '0x596a30 (bottom centre) -> 0x5969cc (bottom left, the delete button\'s place) (data)')
    add(ui.CAVE[0], cave, 'code cave in show_relative_layout_test (dead): f21_bar (0x%x) and f21_menu_bg (0x%x)'
        % (F21_BAR, F21_MENU_BG))
    print('cave:', hex(ui.CAVE[0]), '-', hex(ui.CAVE[0] + len(cave) - 1), f'({len(cave)} of {ui.CAVE[1] - ui.CAVE[0]} '
          'bytes); f21_bar', hex(F21_BAR), 'f21_menu_bg', hex(F21_MENU_BG))
    # no branch from anywhere into a changed word; the first word of the replaced log block and the entry of
    # remove_song are reached as before (the log block by falling through from the blez, remove_song by its calls)
    for e in edits:
        va, n = int(e['va'], 16), len(e['new']) // 2
        if va in (ui.CAVE[0], ui.E_CV_TABLE):
            continue                          # the dead cave (check_dead above) and a data word
        lo_ = va + 4 if va in (E_ACT, REMOVE_SONG) else va
        bt = g.branch_targets(ins, lo_, va + n, exclude=(0, 0))
        assert not bt, (e['va'], bt)
        prev = D(va - 4, 4)[0]
        assert not re.match(r'(b|j)', prev) or va in (E_SDS, E_M3U), (e['va'], prev)   # no changed delay slot
    disl = dis(blk, E_ACT)
    assert disl == ['lui $a0, 0xa2', 'addiu $a0, $a0, -0x7260', 'lui $a1, 0xa2', 'addiu $a1, $a1, -0x70ac',
                    'jal 0x51fad0', 'nop', 'jal 0x5f53b8', 'move $a0, $v0', 'b 0x5bc144', 'nop'], disl
    for va, want in ((ui.E_BAR, ['jal 0x%x' % F21_BAR]), (ui.E_PMV_DRAW, ['jal 0x%x' % F21_MENU_BG]),
                     (ui.E_PMV_ITEM4, ['b 0x591918', 'nop'])):
        assert dis(new[va - BASE:va - BASE + 4 * len(want)], va) == want
    print('no branch into a changed word (delay slots and the replaced log block included)')
    print('cave code:')
    for k, x in enumerate(dis(cave, ui.CAVE[0])):
        print(f'  {ui.CAVE[0] + 4 * k:x}: {x}')

    out = emulate(stock, bytes(new))
    print('emulation (stock vs F21): every delete path above, see the table')
    ui.previews(RES_THEME, RES_EN, out['controls'], os.path.dirname(os.path.abspath(outp)))
    print('wrote research/work/F21/preview_*.png')

    # overlaps with every other spec, src/mods.c and B11
    research = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(outp))))
    others = []
    for p in sorted(glob.glob(os.path.join(research, 'work', '*', 'patch*.json'))):
        if os.path.dirname(os.path.abspath(p)) == os.path.dirname(os.path.abspath(outp)):
            continue   # F21's own spec
        for e in json.load(open(p)).get('edits', []):
            o = int(e['file_offset'], 16); others.append((o, o + len(e['new']) // 2, os.path.relpath(p, research)))
    nspec = len({x[2] for x in others})
    mr = g.mods_ranges(os.path.join(os.path.dirname(research), 'src', 'mods.c'))
    own = {(int(e['file_offset'], 16), int(e['file_offset'], 16) + len(e['new']) // 2) for e in edits}
    others += [(a_, b_, 'src/mods.c') for a_, b_ in mr if (a_, b_) not in own]   # F21's own table in mods.c left out
    others += [(0x6ce538, 0x6ce538 + 504, 'B11 table'), (0x13a21c, 0x13a220, 'B11 code')]
    clash = [(e['va'], hex(c_), hex(d_), p) for e in edits for c_, d_, p in others
             if int(e['file_offset'], 16) < d_ and c_ < int(e['file_offset'], 16) + len(e['new']) // 2]
    assert not clash, clash
    print(f'no overlap with {len(others)} ranges ({nspec} patch*.json files of research/work; '
          f'{len(mr)} src/mods.c ranges; B11)')

    md5_new = hashlib.md5(new).hexdigest()
    for e in edits:
        va = int(e['va'], 16)
        print(f'== {e["va"]} ({e["note"]})')
        if va in (ui.CAVE[0], ui.E_CV_TABLE):
            print(f'  {e["orig"][:64]}... -> {e["new"][:64]}...' if len(e['new']) > 64 else f'  {e["orig"]} -> {e["new"]}')
            continue
        b_, a_ = dis(bytes.fromhex(e['orig']), va), dis(bytes.fromhex(e['new']), va)
        for k in range(max(len(b_), len(a_))):
            print(f'  {va + 4 * k:x}: {b_[k] if k < len(b_) else "":30} -> {a_[k] if k < len(a_) else ""}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'F21',
               'description': 'No delete on the player: the delete controls that delete files are not shown (file '
                              'browser and M3U mark-mode delete button, Now Playing menu "Delete", the playing control '
                              'view\'s delete button, the key menu\'s delete); the deletion itself is '
                              'blocked as well (no do_delete for the file browser and M3U data sets, "failed" messages, '
                              'remove_song removes nothing).  Formatting the card stays.  Removing songs from '
                              'favourites, play lists, recent songs and the library database is unchanged.',
               'cave': 'show_relative_layout_test 0x%x-0x%x (dead): f21_bar 0x%x, f21_menu_bg 0x%x' %
                       (ui.CAVE[0], ui.CAVE[0] + len(cave) - 1, F21_BAR, F21_MENU_BG),
               'functions': {'f21_bar': hex(F21_BAR), 'f21_menu_bg': hex(F21_MENU_BG)},
               'stock_md5': STOCK_MD5, 'patched_md5': md5_new, 'edits': edits},
              open(outp, 'w'), indent=2)
    print('\nwrote', outp, '; stock + F21 md5', md5_new)
    if out_bin:
        open(out_bin, 'wb').write(new)
        print('wrote', out_bin)


if __name__ == '__main__':
    main()
