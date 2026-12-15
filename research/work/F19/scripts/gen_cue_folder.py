"""Build F19: enter a cue sheet like a folder in the file browser (FW1.1.1 player; research/investigations/F19.md).

Usage: python -E -P gen_cue_folder.py <stock player> <out patch.json> [<out patched player>]

Findings (research/investigations/F19.md):
- The file browser is the storage data set (storage_data_set_impl.c): sds_load_data (0x5e791c) lists a
  directory with parse_dir_by_path, copies the folders, M3U files and files into its queue, then
  handle_file_cue -> handle_cue(cue list, insert_cue_to_file_queue, remove_audio_file, 0, data) appends every
  entry of every valid cue sheet (node +8 = 1, +0x14 = struct cue) and removes the audio files they cover.
- Tapping a row: do_click (0x5e8900); a folder row loads "<dir><name>/" into the other list view; a cue entry
  calls add_file(node) with node+4 = data+0xe8 (the listed path); add_file builds the play list with
  parse_dir_files(dir) (0x43a1b0: plain files, then handle_cue(cue list, cue_to_list, rm_audio_file) appends the
  entries and removes the covered files) and searches the tapped item in it.

F19 (one switch): nothing is hidden, and the play list follows the page the user tapped in.
  Directory page: folders, M3U files, one folder row per valid sheet, every plain file (the audio files the
  sheets cover included); no entry rows.  Its play list (parse_dir_files) is the plain files only.
  Sheet page "<dir>/<name>.cue/": the sheet's entries; its play list is that sheet's entries only.
  Mark mode: a marked sheet row adds its entries to the favourites or a play list; real folders still block.
  1. 0x5e7960  sds_load_data: jal parse_dir_by_path -> jal f19_parse (a sheet path lists "<dir>/").
  2. 0x5e7c50  sds_load_data: jal handle_file_cue -> jal f19_cues (directory: one folder row per valid sheet, with a
     remove callback that removes nothing, so the covered audio files stay listed; sheet path: its entries).
  3. 0x5e9310  do_click, cue entry: jal f19_entry_dir (add_file gets data+0xe8, on a sheet page the sheet path).
  4. 0x5ea770  sds_update_playing_data: jal f19_dircmp.
  5. cave 1 (0x682110, browser side) and cave 2 (0x6826a8, play list side), one after the other in the dead
     show_scroll_list_view_test group.
  6. 0x43a260 / 0x43a7fc  parse_dir_files / r_parse_dir_files: jal strcpy -> jal f19_pcopy (the working copy of a
     sheet path is cut to "<dir>/": opendir, the song directories and the cover map see the real directory).
  7. 0x43a3a0 / 0x43a928  insert_to_img_map gets that copy instead of the path argument.
  8. 0x43a6a4 / 0x43ac28  jal handle_cue -> jal f19_pcues: sheet path: the plain files and ISO tracks are dropped
     and handle_cue runs on that sheet alone; directory: no cue handling (plain files only), except for a cue
     entry handed to add_file with a plain directory (resume, other callers): the stock call (entries of the
     valid sheets + uncovered files).
  9. 0x44ab40 / 0x44b818  add_file: jal strcmp (play list directory == tapped item's directory, "same list, no
     reparse") -> jal f19_samelist, which also requires the list kind to match.
 10. 0x44b62c  add_file, cue entry with a list in place: jal strncpy -> jal f19_cueparent (after the stock copy of
     the audio file's directory, a sheet path in node+4 replaces it, so the sheet is compared and parsed).
 11. mark mode: create_storage_song_data_set's pointers ds+0x14 / ds+0x18 / data+0x12c -> f19_add_love /
     f19_add_list / f19_isdirmark (cave 3, the dead show_side_back_test group): a marked sheet row is no folder for
     "dir_not_support" and adds that sheet's entries (the stock records, built by the stock sds_do_add_love /
     sds_do_add_list on a temporary data set), real folders still block.
 12. 0x5e0e58 / 0x5e0e70  file_browser_update_display_path: locate a playing entry by its audio file's name.
A path may be a string literal in the read-only segment ("/mnt/sd_0/", the browser's first load), so no F19 function
writes into a path it receives; the emulation faults on any store into that segment.
"""
import glob, hashlib, json, os, re, sys
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile

BASE = 0x400000
STOCK_MD5 = 'f52f17c351ec086b91154b490472d198'

# libc PLT stubs (names checked against .rel.plt by research/work/F19/scripts/plt.py)
STRLEN, STRRCHR, STRCMP, STRCASECMP = 0xac7800, 0xac7260, 0xac84a0, 0xac7b00
MALLOC, CALLOC, FREE, MEMCPY, STRDUP, STRCPY = 0xac7c70, 0xac6fb0, 0xac7450, 0xac77b0, 0xac83d0, 0xac7940
# player functions
PARSE = 0x5498a4            # parse_dir_by_path(path, &iso_count, &cue_count)
HANDLE_CUE = 0x53bdc0       # handle_cue(list, insert_cb, remove_cb, stop_cb, ctx)
HANDLE_FILE_CUE = 0x5e7628
INS_Q = 0x5e7150            # insert_cue_to_file_queue (storage_data_set_impl.c)
RM_AUDIO = 0x5e725c         # remove_audio_file (storage_data_set_impl.c)
UNLOAD = 0x5e7f98           # sds_unload_data(ds, 0)
LOAD = 0x5e791c             # sds_load_data(ds, path)
GET_DIRS, GET_FILES, GET_CUES, GET_M3US, GET_ISO = 0x54ac30, 0x54ac78, 0x54acc0, 0x54ad08, 0x54ad50
HANDLE_ISO = 0x53e244
FREE_CUE_INFO = 0x516924
SAFE_RELEASE, COPY_STR = 0x53a4c0, 0x53bb84
ADD_FILE = 0x449d38

E_PARSE, E_CUES, E_DIR, E_CMP = 0x5e7960, 0x5e7c50, 0x5e9310, 0x5ea770
CAVE_LO = 0x682110                           # show_scroll_list_view_test (dead, with its helpers)
GROUP = (0x6820b0, 0x682cb8)                 # SetRect .. test_win_msg_handler: only referenced from inside
CAVE_END = GROUP[1]
CAVE1_END = 0x6826a8                         # the end of the browser side code
CAVE2_LO = CAVE1_END                         # the play list side code, after it in the same dead group
CAVE2_END = 0x682960                         # F20 uses 0x682960.. (research/work/F20); N3b 0x682ba0..0x682cb7
BSS = 0xb29e00                               # .bss page tail (zero at start), F19's words:
HAVE = BSS                                   #   +0  kind of the last parsed play list (0 plain files,
                                             #       1 stock entries and files, 2 one sheet)
B_DATA, B_PREV, B_NEXT, B_CNT, B_LAST = 4, 8, 0xc, 0x10, 0x14   # f19_cues/f19_stop/f19_ins state
BSS_USED = (BSS, BSS + 0x18)
# play list sites
PDF, RPDF = 0x43a1b0, 0x43a748               # parse_dir_files, r_parse_dir_files
RA_PDF, RA_RPDF = 0x43a6ac, 0x43ac30         # return addresses of their handle_cue calls
ADD_FILE_END = 0x44d794
STRNCPY = 0xac6fe0
CLEAN_FILE_Q, CLEAN_ISO_Q, CLEAN_CUE_Q, CLEAN_DIR_Q = 0x438fbc, 0x4383a8, 0x4382c4, 0x43912c
CUE_TO_LIST, PL_RM = 0x439b8c, 0x439c28      # parse_dir_files' callbacks (cue_to_list, rm_audio_file)
E_PCOPY, E_PIMG, E_PCUES = 0x43a260, 0x43a3a0, 0x43a6a4
E_RCOPY, E_RIMG, E_RCUES = 0x43a7fc, 0x43a928, 0x43ac28
E_SAME1, E_CPAR, E_SAME2 = 0x44ab40, 0x44b62c, 0x44b818
CAVE1_FUNCS = {'cuepath': 0x682110, 'f19_parse': 0x6821cc, 'f19_cues': 0x68226c, 'f19_ins': 0x6823b8,
            'f19_stop': 0x6823cc, 'purge': 0x682430, 'insert_row': 0x6824cc,
               'f19_entry_dir': 0x6825c0, 'f19_dircmp': 0x682624}

# mark mode and locate
CAVE3 = (0x682cc0, 0x682ff0)                 # dead show_side_back_test group: SetRect 0x682cc0, show_side_back_test,
                                             # draw_content, view_destroy (only referenced from inside itself)
SDS_ADD_LOVE, SDS_ADD_LIST = 0x5ec010, 0x5ece88   # stock ds+0x14 / ds+0x18 of the storage data set
SDS_GET_COUNT, SDS_GET_DATA, SDS_IS_DIR_MARK = 0x5e8664, 0x5e869c, 0x5eb538
SDS_DO_MARK, SDS_GET_POS, CREATE_SDS = 0x5eb47c, 0x5ed9bc, 0x5e76f8
DATA_GET_IS_DIR, DATA_MARK_ALL = 0x69b974, 0x69b7f0
E_LIST, E_LOVE, E_DIRMARK = 0x5e77a4, 0x5e77b4, 0x5e78d4  # create_storage_song_data_set: lui/addiu of ds+0x18, +0x14,
                                                            # data+0x12c (sds_get_is_dir_mark)
E_LOC1, E_LOC2 = 0x5e0e58, 0x5e0e70          # file_browser_update_display_path: the key's cue flag, the cue branch
FBUDP = 0x5e0c6c                             # file_browser_update_display_path

R = {n: i for i, n in enumerate('zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra'.split())}


def le(w): return (w & 0xffffffff).to_bytes(4, 'little')
def hi(a): return ((a + 0x8000) >> 16) & 0xffff
def lo(a): return a & 0xffff


class Asm:
    """A tiny MIPS32 assembler: labels, branches with explicit delay slots, absolute jal/j."""
    def __init__(self, base):
        self.base, self.w, self.lab, self.fix = base, [], {}, []
    def pc(self): return self.base + 4 * len(self.w)
    def L(self, name): assert name not in self.lab, name; self.lab[name] = self.pc()
    def I(self, op, rs, rt, imm): self.w.append(op << 26 | R[rs] << 21 | R[rt] << 16 | (imm & 0xffff))
    def Rr(self, rs, rt, rd, f, sa=0): self.w.append(R[rs] << 21 | R[rt] << 16 | R[rd] << 11 | sa << 6 | f)
    # instructions
    def nop(self): self.w.append(0)
    def addiu(self, rt, rs, imm): self.I(9, rs, rt, imm)
    def sltiu(self, rt, rs, imm): self.I(0xb, rs, rt, imm)
    def ori(self, rt, rs, imm): self.I(0xd, rs, rt, imm)
    def andi(self, rt, rs, imm): self.I(0xc, rs, rt, imm)
    def slt(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x2a)
    def li(self, r, v): self.lui(r, (v >> 16) & 0xffff); self.ori(r, r, v & 0xffff)
    def la_l(self, r, label):
        """lui/addiu of a label's address (resolved in code())."""
        self.fix.append((len(self.w), label, 'h')); self.lui(r, 0)
        self.fix.append((len(self.w), label, 'l')); self.addiu(r, r, 0)
    def lui(self, rt, imm): self.I(0xf, 'zero', rt, imm)
    def lw(self, rt, off, rs): self.I(0x23, rs, rt, off)
    def sw(self, rt, off, rs): self.I(0x2b, rs, rt, off)
    def lbu(self, rt, off, rs): self.I(0x24, rs, rt, off)
    def sb(self, rt, off, rs): self.I(0x28, rs, rt, off)
    def addu(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x21)
    def subu(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x23)
    def move(self, rd, rs): self.addu(rd, rs, 'zero')
    def sll(self, rd, rt, sa): self.Rr('zero', rt, rd, 0, sa)
    def srl(self, rd, rt, sa): self.Rr('zero', rt, rd, 2, sa)
    def sltu(self, rd, rs, rt): self.Rr(rs, rt, rd, 0x2b)
    def jr(self, rs): self.Rr(rs, 'zero', 'zero', 8)
    def jalr(self, rs): self.Rr(rs, 'zero', 'ra', 9)
    def jal(self, t):
        if isinstance(t, str): self.fix.append((len(self.w), t, 'j')); self.w.append(3 << 26)
        else: self.w.append(3 << 26 | (t >> 2) & 0x03ffffff)
    def br(self, op, rs, rt, label): self.fix.append((len(self.w), label, 'b')); self.I(op, rs, rt, 0)
    def beq(self, rs, rt, l): self.br(4, rs, rt, l)
    def bne(self, rs, rt, l): self.br(5, rs, rt, l)
    def beqz(self, rs, l): self.br(4, rs, 'zero', l)
    def bnez(self, rs, l): self.br(5, rs, 'zero', l)
    def b(self, l): self.br(4, 'zero', 'zero', l)
    def j(self, t): self.w.append(2 << 26 | (t >> 2) & 0x03ffffff)
    def la(self, r, a): self.lui(r, hi(a)); self.addiu(r, r, lo(a))
    def enter(self, size, regs):
        self.addiu('sp', 'sp', -size); self.sw('ra', size - 4, 'sp')
        for k, r in enumerate(regs): self.sw(r, size - 8 - 4 * k, 'sp')
    def leave(self, size, regs):
        self.lw('ra', size - 4, 'sp')
        for k, r in enumerate(regs): self.lw(r, size - 8 - 4 * k, 'sp')
        self.jr('ra'); self.addiu('sp', 'sp', size)
    def code(self):
        for k, label, kind in self.fix:
            t = self.lab[label]
            if kind == 'b':
                off = (t - (self.base + 4 * k + 4)) >> 2
                assert -0x8000 <= off < 0x8000
                self.w[k] |= off & 0xffff
            elif kind == 'h':
                self.w[k] |= hi(t)
            elif kind == 'l':
                self.w[k] |= lo(t)
            else:
                self.w[k] |= (t >> 2) & 0x03ffffff
        return b''.join(le(x) for x in self.w)


def gen_cave():
    """Cave 1, the browser side: the listing, the sheet page, a tapped entry, "now playing"."""
    a = Asm(CAVE_LO)

    # cuepath(a0 = path) -> v0 = the '/' before "<name>.cue/" at the end of path, else 0.
    # Read only: the path may be a string literal in the read-only segment ("/mnt/sd_0/" when the browser opens).
    a.L('cuepath')
    a.enter(24, ['s0'])
    a.move('s0', 'a0')
    a.jal(STRLEN); a.move('a0', 's0')
    a.sltiu('v1', 'v0', 7)                 # shortest: "/x.cue/"
    a.bnez('v1', 'cp_no'); a.addu('t9', 's0', 'v0')     # t9 = path + len
    a.addiu('t0', 'zero', 0x2f)
    for off, ch, fold in ((-1, 0x2f, False), (-5, 0x2e, False), (-4, 0x63, True), (-3, 0x75, True), (-2, 0x65, True)):
        a.lbu('v1', off, 't9')
        if fold: a.ori('v1', 'v1', 0x20)   # ASCII case ignored
        a.addiu('t1', 'zero', ch)
        a.bne('v1', 't1', 'cp_no'); a.nop()
    a.addiu('v0', 't9', -6)
    a.L('cp_scan')                         # the '/' before the name
    a.sltu('v1', 'v0', 's0')
    a.bnez('v1', 'cp_no'); a.nop()
    a.lbu('v1', 0, 'v0')
    a.bne('v1', 't0', 'cp_scan'); a.addiu('v0', 'v0', -1)
    a.b('cp_ret'); a.addiu('v0', 'v0', 1)
    a.L('cp_no')
    a.move('v0', 'zero')
    a.L('cp_ret')
    a.leave(24, ['s0'])

    # f19_parse(a0 = path, a1, a2): parse_dir_by_path of the path, or of a copy cut to the sheet's directory
    a.L('f19_parse')
    a.enter(40, ['s0', 's1', 's2', 's3', 's4'])
    a.move('s0', 'a0'); a.move('s1', 'a1'); a.move('s2', 'a2')
    a.jal('cuepath'); a.move('a0', 's0')
    a.beqz('v0', 'fp_plain'); a.subu('s4', 'v0', 's0')  # s4 = offset of the '/'
    a.jal(STRDUP); a.move('a0', 's0')
    a.move('s3', 'v0')
    a.addu('t0', 's3', 's4')
    a.sb('zero', 1, 't0')                  # the copy: "<dir>/"
    a.move('a0', 's3'); a.move('a1', 's1')
    a.jal(PARSE); a.move('a2', 's2')
    a.move('s4', 'v0')
    a.jal(FREE); a.move('a0', 's3')
    a.b('fp_ret'); a.move('v0', 's4')
    a.L('fp_plain')
    a.move('a0', 's0'); a.move('a1', 's1')
    a.jal(PARSE); a.move('a2', 's2')
    a.L('fp_ret')
    a.leave(40, ['s0', 's1', 's2', 's3', 's4'])

    # f19_cues(a0 = data); $fp = sds_load_data's frame (0x2c path, 0x48 data set); never writes the path
    regs = ['s0', 's1', 's2', 's3', 's4', 's5']
    a.L('f19_cues')
    a.enter(56, regs)
    a.move('s0', 'a0')
    a.lw('s2', 0xec, 's0')                 # remove_audio_file's running count, restored at the end
    a.jal('cuepath'); a.lw('a0', 0x2c, 'fp')
    a.move('s1', 'v0')                     # sheet path: '/' before the sheet name; directory: 0
    a.jal(GET_CUES); a.move('s5', 'zero')
    a.move('s3', 'v0')                     # the directory's cue list
    a.bnez('s1', 'fc_sheet'); a.sw('s0', 0x10, 'sp')   # 5th argument of handle_cue: data
    # directory: one handle_cue call over every sheet, as stock (so a sheet is judged against the earlier
    # ones); f19_ins counts the entries, f19_stop runs before every sheet and adds the row of the previous one
    a.beqz('s3', 'fc_ret'); a.lui('t0', hi(BSS))
    a.sw('s0', lo(BSS + B_DATA), 't0')
    a.sw('zero', lo(BSS + B_PREV), 't0')
    a.sw('s3', lo(BSS + B_NEXT), 't0')
    a.sw('zero', lo(BSS + B_CNT), 't0')
    a.sw('zero', lo(BSS + B_LAST), 't0')
    a.move('a0', 's3')
    a.la('a1', 0); fix_ins = len(a.w) - 2
    a.la_l('a2', 'f19_norm')               # a remove callback that removes nothing (covered files stay listed)
    a.la('a3', 0); fix_stop = len(a.w) - 2
    a.jal(HANDLE_CUE); a.nop()
    a.jal('f19_stop'); a.nop()             # the row of the last sheet
    a.jal('purge'); a.move('a0', 's0')     # take the entries out again
    a.b('fc_ret'); a.move('s5', 'v0')
    # sheet path: only that sheet's entries
    a.L('fc_sheet')
    a.lw('a0', 0x48, 'fp')
    a.jal(UNLOAD); a.move('a1', 'zero')    # drop the directory's rows
    a.L('fc_loop')
    a.beqz('s3', 'fc_ret'); a.nop()
    a.lw('t0', 0, 's3'); a.addiu('t0', 't0', 2)        # the sheet's file name
    a.addiu('t1', 's1', 1)                 # the name in the path, ended by '/'
    a.addiu('t4', 'zero', 0x2f)
    a.L('fc_cmp')
    a.lbu('t2', 0, 't0'); a.lbu('t3', 0, 't1')
    a.beq('t3', 't4', 'fc_tail'); a.nop()
    a.bne('t2', 't3', 'fc_skip'); a.addiu('t0', 't0', 1)
    a.b('fc_cmp'); a.addiu('t1', 't1', 1)
    a.L('fc_tail')
    a.beqz('t2', 'fc_go'); a.nop()
    a.L('fc_skip')
    a.b('fc_loop'); a.lw('s3', 0x1c, 's3')
    a.L('fc_go')
    a.lw('s4', 0x1c, 's3')
    a.sw('zero', 0x1c, 's3')               # this sheet alone
    a.move('a0', 's3')
    a.la('a1', INS_Q)
    a.la('a2', RM_AUDIO)
    a.jal(HANDLE_CUE); a.move('a3', 'zero')
    a.sw('s4', 0x1c, 's3')                 # relink the cue list
    a.move('s5', 'v0')
    a.L('fc_ret')
    a.sw('s2', 0xec, 's0')
    a.move('v0', 's5')
    a.leave(56, regs)

    # f19_ins(a0 = entry node, a1 = data): count, then stock insert_cue_to_file_queue
    a.L('f19_ins')
    a.lui('t0', hi(BSS))
    a.lw('t1', lo(BSS + B_CNT), 't0')
    a.addiu('t1', 't1', 1)
    a.j(INS_Q); a.sw('t1', lo(BSS + B_CNT), 't0')

    # f19_stop(): handle_cue's stop callback, called before every sheet; returns 0 (go on)
    a.L('f19_stop')
    a.enter(24, ['s0'])
    a.la('s0', BSS)
    a.lw('a0', B_PREV, 's0')               # the sheet handle_cue has just finished
    a.beqz('a0', 'st_adv'); a.lw('t0', B_CNT, 's0')
    a.lw('t1', B_LAST, 's0')
    a.beq('t0', 't1', 'st_adv'); a.nop()   # no entries: rejected sheet, no row
    a.jal('insert_row'); a.lw('a1', B_DATA, 's0')
    a.lw('t0', B_CNT, 's0')
    a.L('st_adv')
    a.sw('t0', B_LAST, 's0')
    a.lw('t1', B_NEXT, 's0')
    a.beqz('t1', 'st_ret'); a.sw('t1', B_PREV, 's0')
    a.lw('t2', 0x1c, 't1')
    a.sw('t2', B_NEXT, 's0')
    a.L('st_ret')
    a.move('v0', 'zero')
    a.leave(24, ['s0'])

    # purge(a0 = data) -> v0: unlink and free every cue entry node (+8 == 1) of the queue
    regs = ['s0', 's1', 's2', 's3']
    a.L('purge')
    a.enter(40, regs)
    a.move('s0', 'a0'); a.move('s3', 'zero')
    a.lw('s1', 0xe0, 's0')
    a.L('pg_loop')
    a.beqz('s1', 'pg_end'); a.nop()
    a.lw('s2', 0x1c, 's1')
    a.lbu('t0', 8, 's1')
    a.addiu('t1', 'zero', 1)
    a.bne('t0', 't1', 'pg_next'); a.lw('t2', 0x20, 's1')
    a.beqz('s2', 'pg_tail'); a.nop()
    a.b('pg_link'); a.sw('t2', 0x20, 's2')
    a.L('pg_tail')
    a.sw('t2', 0xe4, 's0')
    a.L('pg_link')
    a.sw('s2', 0, 't2')
    a.jal(FREE_CUE_INFO); a.lw('a0', 0x14, 's1')
    a.jal(FREE); a.lw('a0', 0, 's1')
    a.jal(FREE); a.move('a0', 's1')
    a.addiu('s3', 's3', 1)
    a.L('pg_next')
    a.b('pg_loop'); a.move('s1', 's2')
    a.L('pg_end')
    a.move('v0', 's3')
    a.leave(40, regs)

    # insert_row(a0 = cue list node, a1 = data): a folder row for the sheet, after the folder/M3U rows
    regs = ['s0', 's1', 's2']
    a.L('insert_row')
    a.enter(40, regs)
    a.move('s0', 'a0'); a.move('s1', 'a1')
    a.addiu('a0', 'zero', 1)
    a.jal(CALLOC); a.addiu('a1', 'zero', 0x2c)
    a.move('s2', 'v0')
    a.jal(MALLOC); a.addiu('a0', 'zero', 0x202)
    a.sw('v0', 0, 's2')
    a.move('a0', 'v0'); a.lw('a1', 0, 's0')
    a.jal(MEMCPY); a.addiu('a2', 'zero', 0x202)
    a.lw('t0', 0, 's2')
    a.addiu('t1', 'zero', 4)
    a.sb('t1', 0, 't0')                    # d_type 4: a folder row
    a.sb('t1', 1, 't0')                    # category 4: the folder icon
    a.lbu('t1', 2, 't0')
    a.ori('t1', 't1', 0x20)
    a.addiu('t2', 't1', -0x61)
    a.sltiu('t2', 't2', 26)
    a.beqz('t2', 'ir_code'); a.nop()       # not a Latin letter: sort code 0 ('#')
    a.sll('t1', 't1', 16)
    a.sw('t1', 0x28, 's2')                 # sort code: the first letter
    a.L('ir_code')
    a.jal(STRDUP); a.lw('a0', 4, 's0')
    a.sw('v0', 4, 's2')                    # the sheet's directory
    a.addiu('t0', 's1', 0xe0)
    a.L('ir_find')
    a.lw('t1', 0, 't0')
    a.beqz('t1', 'ir_ins'); a.nop()
    a.lw('t2', 0, 't1')
    a.lbu('t2', 0, 't2')
    a.addiu('t3', 'zero', 4)
    a.beq('t2', 't3', 'ir_skip'); a.addiu('t3', 'zero', 0xa)
    a.bne('t2', 't3', 'ir_ins'); a.nop()
    a.L('ir_skip')
    a.b('ir_find'); a.addiu('t0', 't1', 0x1c)
    a.L('ir_ins')                          # t0 = link, t1 = the node it points to
    a.sw('t1', 0x1c, 's2')
    a.sw('t0', 0x20, 's2')
    a.addiu('t2', 's2', 0x1c)
    a.beqz('t1', 'ir_tail'); a.nop()
    a.b('ir_set'); a.sw('t2', 0x20, 't1')
    a.L('ir_tail')
    a.sw('t2', 0xe4, 's1')
    a.L('ir_set')
    a.sw('s2', 0, 't0')
    a.leave(40, regs)

    # f19_entry_dir(a0 = data) -> v1: the directory for a tapped cue entry (do_click): data+0xe8 itself, so a
    # sheet page hands add_file the sheet path "<dir>/<name>.cue/" (parse_dir_files then lists that sheet alone)
    a.L('f19_entry_dir')
    a.jr('ra'); a.lw('v1', 0xe8, 'a0')
    # f19_norm(): f19_cues' remove callback in a directory: removes nothing, so the covered files stay rows
    a.L('f19_norm')
    a.jr('ra'); a.move('v0', 'zero')
    while a.pc() < CAVE1_FUNCS['f19_dircmp']:   # padding up to f19_dircmp's fixed address
        a.nop()

    # f19_dircmp(a0 = data+0xe8, a1 = playing song's directory) -> 0 if equal (sds_update_playing_data);
    # for a sheet path only its "<dir>/" part is compared; nothing is written
    regs = ['s0', 's1']
    a.L('f19_dircmp')
    a.enter(32, regs)
    a.move('s0', 'a0'); a.move('s1', 'a1')
    a.jal('cuepath'); a.nop()
    a.beqz('v0', 'dc_plain'); a.addiu('t9', 'v0', 1)    # t9 = end of "<dir>/"
    a.move('t0', 's0'); a.move('t1', 's1')
    a.L('dc_loop')
    a.beq('t0', 't9', 'dc_end'); a.nop()
    a.lbu('t2', 0, 't0'); a.lbu('t3', 0, 't1')
    a.bne('t2', 't3', 'dc_ne'); a.addiu('t0', 't0', 1)
    a.b('dc_loop'); a.addiu('t1', 't1', 1)
    a.L('dc_end')
    a.lbu('t3', 0, 't1')
    a.b('dc_ret'); a.move('v0', 't3')      # 0 only if the playing directory ends here too
    a.L('dc_ne')
    a.b('dc_ret'); a.addiu('v0', 'zero', 1)
    a.L('dc_plain')
    a.move('a0', 's0')
    a.jal(STRCMP); a.move('a1', 's1')
    a.L('dc_ret')
    a.leave(32, regs)

    for k, name in ((fix_ins, 'f19_ins'), (fix_stop, 'f19_stop')):
        a.w[k] |= hi(a.lab[name]); a.w[k + 1] |= lo(a.lab[name])
    return a.code(), a.lab


def gen_cave2(lab1):
    """Cave 2, the play list side (parse_dir_files, r_parse_dir_files, add_file)."""
    a = Asm(CAVE2_LO)
    cuepath = lab1['cuepath']

    # f19_pcopy(a0 = dst, a1 = path): parse_dir_files' strcpy into its calloc'ed working copy; a sheet path
    # "<dir>/<name>.cue/" is cut to "<dir>/" in the copy (only the copy is written; the path may be read-only)
    a.L('f19_pcopy')
    a.enter(24, ['s0'])
    a.move('s0', 'a0')
    a.jal(STRCPY); a.nop()
    a.jal(cuepath); a.move('a0', 's0')
    a.beqz('v0', 'pk_ret'); a.nop()
    a.sb('zero', 1, 'v0')                  # the copy: "<dir>/"
    a.L('pk_ret')
    a.move('v0', 's0')
    a.leave(24, ['s0'])

    # f19_pcues(a0 = cue list, a1 = cue_to_list, a2 = rm_audio_file, a3 = 0, 0x10(sp) = 0): in place of
    # handle_cue in parse_dir_files / r_parse_dir_files ($fp = their frame; the path is 0x48($fp) / 0x50($fp))
    regs = ['s0', 's1', 's2', 's3', 's4', 's5']
    a.L('f19_pcues')
    a.enter(48, regs)
    a.move('s0', 'a0'); a.move('s1', 'a1'); a.move('s2', 'a2'); a.move('s3', 'a3'); a.move('s5', 'ra')
    a.li('t0', RA_RPDF)
    a.bne('s5', 't0', 'pc_path'); a.lw('a0', 0x48, 'fp')     # parse_dir_files' path argument
    a.lw('a0', 0x50, 'fp')                                   # r_parse_dir_files' path argument
    a.L('pc_path')
    a.jal(cuepath); a.nop()
    a.bnez('v0', 'pc_sheet'); a.move('s4', 'v0')
    # a directory: plain files only, unless add_file asked for a cue entry with a plain directory
    a.li('t0', RA_PDF)
    a.bne('s5', 't0', 'pc_plain'); a.nop()
    a.lw('t1', 0x44, 'fp')                 # parse_dir_files' return address
    a.li('t2', ADD_FILE)
    a.sltu('t3', 't1', 't2')
    a.bnez('t3', 'pc_plain'); a.nop()
    a.li('t2', ADD_FILE_END)
    a.sltu('t3', 't1', 't2')
    a.beqz('t3', 'pc_plain'); a.nop()
    a.lw('t2', 0x40, 'fp')                 # add_file's $fp
    a.lw('t2', 0x240, 't2')                # the tapped item
    a.beqz('t2', 'pc_plain'); a.nop()
    a.lbu('t3', 8, 't2')                   # a cue entry?
    a.beqz('t3', 'pc_plain'); a.nop()
    a.addiu('t0', 'zero', 1)               # the stock list: entries of the valid sheets + uncovered files
    a.lui('t1', hi(HAVE)); a.sw('t0', lo(HAVE), 't1')
    a.move('a0', 's0'); a.move('a1', 's1'); a.move('a2', 's2'); a.move('a3', 's3')
    a.lw('ra', 44, 'sp')
    for k, r in enumerate(regs): a.lw(r, 40 - 4 * k, 'sp')
    a.j(HANDLE_CUE); a.addiu('sp', 'sp', 48)            # tail call; the caller's 0x10(sp) argument is intact
    a.L('pc_plain')
    a.lui('t1', hi(HAVE)); a.sw('zero', lo(HAVE), 't1')
    a.b('pc_ret'); a.move('v0', 'zero')
    # a sheet: drop the plain files and ISO tracks, then that sheet's entries alone, in sheet order
    a.L('pc_sheet')
    a.addiu('t0', 'zero', 2)
    a.lui('t1', hi(HAVE)); a.sw('t0', lo(HAVE), 't1')
    a.jal(CLEAN_FILE_Q); a.nop()
    a.jal(CLEAN_ISO_Q); a.nop()
    a.L('pc_loop')
    a.beqz('s0', 'pc_ret'); a.move('v0', 'zero')
    a.lw('t0', 0, 's0'); a.addiu('t0', 't0', 2)        # the sheet's file name
    a.addiu('t1', 's4', 1)                 # the name in the path, ended by '/'
    a.addiu('t4', 'zero', 0x2f)
    a.L('pc_cmp')
    a.lbu('t2', 0, 't0'); a.lbu('t3', 0, 't1')
    a.beq('t3', 't4', 'pc_tail'); a.nop()
    a.bne('t2', 't3', 'pc_skip'); a.addiu('t0', 't0', 1)
    a.b('pc_cmp'); a.addiu('t1', 't1', 1)
    a.L('pc_tail')
    a.beqz('t2', 'pc_go'); a.nop()
    a.L('pc_skip')
    a.b('pc_loop'); a.lw('s0', 0x1c, 's0')
    a.L('pc_go')
    a.lw('s5', 0x1c, 's0')
    a.sw('zero', 0x1c, 's0')               # this sheet alone
    a.sw('zero', 0x10, 'sp')               # handle_cue's 5th argument (0, as parse_dir_files passes)
    a.move('a0', 's0'); a.move('a1', 's1'); a.move('a2', 's2')
    a.jal(HANDLE_CUE); a.move('a3', 'zero')
    a.sw('s5', 0x1c, 's0')                 # relink (clean_cue_queue frees the whole list)
    a.L('pc_ret')
    a.leave(48, regs)

    # f19_samelist(a0 = list_service+0xc, a1 = directory of the tapped item) -> 0 = "the play list in place is the
    # one for this item" (add_file then searches it without parsing again); $fp = add_file's frame (0x240 = item)
    a.L('f19_samelist')
    a.enter(32, ['s0', 's1'])
    a.move('s0', 'a0'); a.move('s1', 'a1')
    a.jal(STRCMP); a.nop()
    a.bnez('v0', 'sl_ret'); a.nop()
    a.jal(cuepath); a.move('a0', 's1')
    a.bnez('v0', 'sl_ret'); a.move('v0', 'zero')        # a sheet path: that sheet's own list
    a.lw('t0', 0x240, 'fp')
    a.lbu('t0', 8, 't0')                   # 1: a cue entry is tapped (wants the stock list), 0: a file (plain)
    a.lui('t1', hi(HAVE)); a.lw('t1', lo(HAVE), 't1')
    a.beq('t0', 't1', 'sl_ret'); a.move('v0', 'zero')
    a.addiu('v0', 'zero', 1)               # another kind of list for the same directory: parse again
    a.L('sl_ret')
    a.leave(32, ['s0', 's1'])

    # f19_cueparent(a0 = dst, a1 = audio file, a2 = n): add_file's strncpy of the audio file's directory into
    # 0xbc($fp); then a sheet path in the item's directory (node+4) takes its place for the compare and the parse
    a.L('f19_cueparent')
    a.enter(24, ['s0'])
    a.jal(STRNCPY); a.nop()
    a.lw('s0', 0x240, 'fp')
    a.lw('a0', 4, 's0')
    a.beqz('a0', 'cq_ret'); a.nop()
    a.jal(cuepath); a.nop()
    a.beqz('v0', 'cq_ret'); a.nop()
    a.lw('t0', 4, 's0')
    a.sw('t0', 0xbc, 'fp')
    a.L('cq_ret')
    a.leave(24, ['s0'])
    return a.code(), a.lab


def gen_cave3(lab1):
    """Cave 3 (CAVE3), mark mode: favourite / add to play list of a marked sheet row."""
    a = Asm(CAVE3[0])

    # f19_issheet(a0 = row node) -> v0 = 1 for a sheet row (d_type 4, name ending in ".cue", ASCII case ignored,
    # at least one character before it), else 0.  Leaf: uses t0-t3 and v0 only (f19_add relies on that).
    a.L('f19_issheet')
    a.lw('t0', 0, 'a0')                    # name buffer: [0] d_type, [1] category, [2..] name
    a.lbu('t1', 0, 't0')
    a.addiu('t2', 'zero', 4)
    a.bne('t1', 't2', 'is_no'); a.addiu('t0', 't0', 2)
    a.move('t3', 't0')
    a.L('is_len')
    a.lbu('t1', 0, 't3')
    a.bnez('t1', 'is_len'); a.addiu('t3', 't3', 1)       # t3 = the byte after the NUL
    a.subu('t1', 't3', 't0')               # length + 1
    a.sltiu('t1', 't1', 6)
    a.bnez('t1', 'is_no'); a.addiu('t3', 't3', -5)      # t3 = the '.' of ".cue"
    a.li('t2', 0x6575632e)                 # ".cue", compared byte by byte with bit 0x20 set ('.' has it already;
    a.L('is_cmp')                          # FAT names cannot hold the control character 0x0e)
    a.lbu('t1', 0, 't3'); a.ori('t1', 't1', 0x20)
    a.andi('t0', 't2', 0xff)
    a.bne('t1', 't0', 'is_no'); a.srl('t2', 't2', 8)
    a.bnez('t2', 'is_cmp'); a.addiu('t3', 't3', 1)
    a.jr('ra'); a.addiu('v0', 'zero', 1)
    a.L('is_no')
    a.jr('ra'); a.move('v0', 'zero')

    # f19_isdirmark(a0 = row data X; X+8 = the item, item+0xc = the stock folder mark, item+0 = the node): in place of
    # sds_get_is_dir_mark (data+0x12c, asked by data_get_is_dir before favourite and add to play list); a marked sheet
    # row is no folder, so only real folders still give "dir_not_support"
    a.L('f19_isdirmark')
    a.lw('t0', 8, 'a0')
    a.lw('v0', 0xc, 't0')
    a.beqz('v0', 'dm_ret'); a.addiu('sp', 'sp', -24)
    a.sw('ra', 20, 'sp')
    a.jal('f19_issheet'); a.lw('a0', 0, 't0')
    a.sltiu('v0', 'v0', 1)
    a.lw('ra', 20, 'sp')
    a.L('dm_ret')
    a.jr('ra'); a.addiu('sp', 'sp', 24)

    # f19_add_love(a0 = ds) / f19_add_list(a0 = ds, a1 = play list): ds+0x14 / ds+0x18 of the storage data set
    a.L('f19_add_love')
    a.lui('a2', hi(SDS_ADD_LOVE))
    a.b('f19_add'); a.addiu('a2', 'a2', lo(SDS_ADD_LOVE))
    a.L('f19_add_list')
    a.la('a2', SDS_ADD_LIST)
    # f19_add(a0 = ds, a1 = argument, a2 = the stock function).  No marked sheet row: the stock function on the data
    # set (unchanged behaviour).  Otherwise the stock function runs once on a temporary data set (ds+0xc =
    # sds_get_count, ds+0x44 = data with +0xf0 count, +0xf8 items {node, mark 1}) holding the entries of every marked
    # sheet (handle_cue on that sheet alone, as for a sheet page) and then every other marked row; the real data set is
    # only read (the call runs in a worker thread while the window can redraw).  Result: the stock function's.
    # Frame: 0x10 handle_cue's 5th argument, 0x14 ctx {head, tail link, count}, 0x20 result, 0x28 a cue list node
    # for handle_cue (+0 the row's name buffer, +4 its directory, +0x1c next = 0; handle_cue only reads these).
    regs = ['s0', 's1', 's2', 's3', 's4', 's5', 's6']
    a.L('f19_add')
    a.enter(0x68, regs)
    a.move('s0', 'a0'); a.move('s1', 'a1'); a.move('s2', 'a2')
    a.sw('zero', 0x14, 'sp'); a.addiu('t0', 'sp', 0x14); a.sw('t0', 0x18, 'sp'); a.sw('zero', 0x1c, 'sp')
    a.sw('zero', 0x28 + 0x1c, 'sp')
    a.move('s5', 'zero')                   # marked rows that are not sheet rows
    a.move('s6', 'zero')                   # marked sheet rows
    a.lw('t0', 0x44, 's0')
    a.lw('s4', 0xf0, 't0')                 # rows
    a.lw('s3', 0xf8, 't0')                 # items: 20 bytes, +0 node, +4 mark
    a.L('ad_p1')
    a.beqz('s4', 'ad_p1_end'); a.nop()
    a.lw('t1', 4, 's3')
    a.beqz('t1', 'ad_p1_next'); a.nop()
    a.jal('f19_issheet'); a.lw('a0', 0, 's3')
    a.bnez('v0', 'ad_p1_sheet'); a.nop()
    a.b('ad_p1_next'); a.addiu('s5', 's5', 1)
    a.L('ad_p1_sheet')
    a.addiu('s6', 's6', 1)
    a.lw('t0', 0, 's3')
    a.lw('t1', 0, 't0'); a.sw('t1', 0x28, 'sp')
    a.lw('t1', 4, 't0'); a.sw('t1', 0x2c, 'sp')
    a.addiu('t0', 'sp', 0x14); a.sw('t0', 0x10, 'sp')    # ctx
    a.addiu('a0', 'sp', 0x28)
    a.la_l('a1', 'f19_collect')
    a.la('a2', lab1['f19_norm'])           # removes nothing
    a.jal(HANDLE_CUE); a.move('a3', 'zero')
    a.L('ad_p1_next')
    a.addiu('s4', 's4', -1)
    a.b('ad_p1'); a.addiu('s3', 's3', 20)
    a.L('ad_p1_end')
    a.bnez('s6', 'ad_sheets'); a.lw('t0', 0x1c, 'sp')
    a.move('a0', 's0')                     # no marked sheet row: the stock function on the data set itself
    a.jalr('s2'); a.move('a1', 's1')
    a.b('ad_ret'); a.sw('v0', 0x20, 'sp')
    a.L('ad_sheets')
    a.addu('s5', 's5', 't0')               # items of the temporary set
    a.beqz('s5', 'ad_none'); a.nop()
    a.addiu('a0', 'zero', 1)
    a.jal(CALLOC); a.addiu('a1', 'zero', 0x48)
    a.move('s6', 'v0')                     # temporary ds
    a.la('t0', SDS_GET_COUNT); a.sw('t0', 0xc, 's6')
    a.addiu('a0', 'zero', 1)
    a.jal(CALLOC); a.addiu('a1', 'zero', 0x138)
    a.sw('v0', 0x44, 's6'); a.sw('s5', 0xf0, 'v0')
    a.move('s4', 'v0')
    a.move('a0', 's5')
    a.jal(CALLOC); a.addiu('a1', 'zero', 20)
    a.sw('v0', 0xf8, 's4')
    a.move('s4', 'v0')                     # write pointer
    a.lw('t0', 0x14, 'sp'); a.addiu('t2', 'zero', 1)
    a.L('ad_fe')                           # the entries of the marked sheets, in row and sheet order
    a.beqz('t0', 'ad_fo0'); a.nop()
    a.sw('t0', 0, 's4'); a.sw('t2', 4, 's4'); a.addiu('s4', 's4', 20)
    a.b('ad_fe'); a.lw('t0', 0x1c, 't0')
    a.L('ad_fo0')
    a.lw('t0', 0x44, 's0')
    a.lw('s5', 0xf0, 't0')
    a.lw('s3', 0xf8, 't0')
    a.L('ad_fo')                           # then the other marked rows in row order (sheet rows precede file rows)
    a.beqz('s5', 'ad_call'); a.nop()
    a.lw('t1', 4, 's3')
    a.beqz('t1', 'ad_fo_next'); a.nop()
    a.jal('f19_issheet'); a.lw('a0', 0, 's3')
    a.bnez('v0', 'ad_fo_next'); a.lw('t0', 0, 's3')
    a.addiu('t2', 'zero', 1)
    a.sw('t0', 0, 's4'); a.sw('t2', 4, 's4'); a.addiu('s4', 's4', 20)
    a.L('ad_fo_next')
    a.addiu('s5', 's5', -1)
    a.b('ad_fo'); a.addiu('s3', 's3', 20)
    a.L('ad_call')
    a.move('a0', 's6')
    a.jalr('s2'); a.move('a1', 's1')
    a.sw('v0', 0x20, 'sp')
    a.lw('t0', 0x44, 's6')                 # free the temporary set ...
    a.jal(FREE); a.lw('a0', 0xf8, 't0')
    a.jal(FREE); a.lw('a0', 0x44, 's6')
    a.jal(FREE); a.move('a0', 's6')
    a.lw('s4', 0x14, 'sp')                 # ... and the entries, as sds_unload_data frees an entry row
    a.L('ad_free')
    a.beqz('s4', 'ad_ret'); a.nop()
    a.lw('s6', 0x1c, 's4')
    a.jal(FREE_CUE_INFO); a.lw('a0', 0x14, 's4')
    a.jal(FREE); a.lw('a0', 0, 's4')
    a.jal(FREE); a.move('a0', 's4')
    a.b('ad_free'); a.move('s4', 's6')
    a.L('ad_none')                         # marked sheets without entries and nothing else: "batch addition failed"
    a.addiu('t0', 'zero', -2); a.sw('t0', 0x20, 'sp')
    a.L('ad_ret')
    a.lw('v0', 0x20, 'sp')
    a.leave(0x68, regs)

    # f19_collect(a0 = entry node, a1 = ctx): handle_cue's insert callback; appends the entry to ctx's list
    a.L('f19_collect')
    a.sw('zero', 0x1c, 'a0')
    a.lw('t0', 4, 'a1'); a.sw('a0', 0, 't0')
    a.addiu('t0', 'a0', 0x1c); a.sw('t0', 4, 'a1')
    a.lw('t0', 8, 'a1'); a.addiu('t0', 't0', 1)
    a.jr('ra'); a.sw('t0', 8, 'a1')
    return a.code(), a.lab


# ---------------------------------------------------------------- emulation

class WriteFault(Exception):
    """A store into the first PT_LOAD segment (R+X on the device: SIGSEGV, the player's signal_handler exits)."""


class Mem:
    """Sparse memory; pages of the first PT_LOAD segment (code and rodata) start as the file's bytes."""
    def __init__(self, img=b''): self.p, self.img = {}, img
    def _pg(self, a):
        k = a >> 12
        if k not in self.p:
            pg = bytearray(4096)
            o = (k << 12) - BASE
            if 0 <= o < 0x6c8640:
                pg[:] = self.img[o:o + 4096].ljust(4096, b'\0')
            self.p[k] = pg
        return self.p[k]
    def rb(self, a): return self._pg(a)[a & 0xfff]
    def ro(self, a):
        if self.img and BASE <= a < BASE + 0x6c8640:
            raise WriteFault(a)
    def wb(self, a, v): self.ro(a); self._pg(a)[a & 0xfff] = v & 0xff
    def r32(self, a):
        assert a % 4 == 0, hex(a)
        return int.from_bytes(self._pg(a)[a & 0xfff:(a & 0xfff) + 4], 'little')
    def w32(self, a, v):
        assert a % 4 == 0, hex(a)
        self.ro(a)
        self._pg(a)[a & 0xfff:(a & 0xfff) + 4] = (v & 0xffffffff).to_bytes(4, 'little')
    def cstr(self, a):
        out = bytearray()
        while self.rb(a): out.append(self.rb(a)); a += 1
        return out.decode('latin-1')
    def wstr(self, a, s):
        for k, ch in enumerate(s.encode('latin-1') + b'\0'): self.wb(a + k, ch)


RET = 0x7ff00000                 # magic return address
CAVE_IMG_BASE = None


class Cpu:
    def __init__(self, img):
        self.img, self.m, self.r = img, Mem(img), [0] * 32
        self.stubs, self.heap, self.live, self.log = {}, 0x20000000, {}, []
        self.text = (0x418c90, 0x418c90 + 0x5decf0)
    # heap
    def alloc(self, n, zero=True):
        a = self.heap; self.heap += (n + 15) & ~7
        for k in range(n): self.m.wb(a + k, 0)
        self.live[a] = n
        return a
    def free(self, a):
        if a == 0: return
        assert a in self.live, f'free of non-live {a:#x}'
        del self.live[a]
    def strdup(self, s):
        a = self.alloc(len(s.encode('latin-1')) + 1); self.m.wstr(a, s); return a
    # execution
    def fetch(self, pc):
        assert self.text[0] <= pc < self.text[1], hex(pc)
        return int.from_bytes(self.img[pc - BASE:pc - BASE + 4], 'little')
    def call(self, pc, *args, stack_args=()):
        saved = list(self.r)
        r = self.r
        sp = r[29] - 0x100 if r[29] else 0x7fe00000
        r[29] = sp
        for k, v in enumerate(args): r[4 + k] = v
        for k, v in enumerate(stack_args): self.m.w32(sp + 0x10 + 4 * k, v)
        r[31] = RET
        self.run(pc)
        v0, v1 = r[2], r[3]
        for k in (16, 17, 18, 19, 20, 21, 22, 23, 29, 30):
            assert r[k] == saved[k] or (k == 29 and r[k] == sp), f'callee-saved ${k} not restored after {pc:#x}'
        self.r[:] = saved; self.r[2], self.r[3] = v0, v1
        return v0
    def run(self, pc, stop=(RET,), limit=2_000_000):
        r, m = self.r, self.m
        u = lambda x: x & 0xffffffff
        s32 = lambda x: x - (1 << 32) if x & 0x80000000 else x
        npc = pc + 4
        for _ in range(limit):
            r[0] = 0
            if pc in stop:
                return pc
            if pc in self.stubs:
                ra = r[31]
                v = self.stubs[pc](self)
                if v is not None: r[2] = u(v)
                pc, npc = ra, ra + 4
                continue
            w = self.fetch(pc)
            op, rs, rt, rd, sa, f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
            imm = w & 0xffff; simm = imm - 0x10000 if imm & 0x8000 else imm
            nxt = npc + 4
            if op == 0:
                if f == 0x21: r[rd] = u(r[rs] + r[rt])
                elif f == 0x23: r[rd] = u(r[rs] - r[rt])
                elif f == 0x25: r[rd] = r[rs] | r[rt]
                elif f == 0x24: r[rd] = r[rs] & r[rt]
                elif f == 0x26: r[rd] = r[rs] ^ r[rt]
                elif f == 0x27: r[rd] = u(~(r[rs] | r[rt]))
                elif f == 0x04: r[rd] = u(r[rt] << (r[rs] & 31))
                elif f == 0x06: r[rd] = r[rt] >> (r[rs] & 31)
                elif f == 0x2a: r[rd] = int(s32(r[rs]) < s32(r[rt]))
                elif f == 0x2b: r[rd] = int(r[rs] < r[rt])
                elif f == 0x00: r[rd] = u(r[rt] << sa)
                elif f == 0x02: r[rd] = r[rt] >> sa
                elif f == 0x03: r[rd] = u(s32(r[rt]) >> sa)
                elif f == 0x08: nxt = r[rs]
                elif f == 0x09: r[rd] = pc + 8; nxt = r[rs]
                else: raise ValueError(f'{pc:#x}: {w:#010x}')
            elif op == 1:
                if rt == 1 and s32(r[rs]) >= 0: nxt = u(npc + (simm << 2))
                elif rt == 0 and s32(r[rs]) < 0: nxt = u(npc + (simm << 2))
                elif rt not in (0, 1): raise ValueError(hex(pc))
            elif op == 2: nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 3: r[31] = pc + 8; nxt = (pc & 0xf0000000) | (w & 0x03ffffff) << 2
            elif op == 4:
                if r[rs] == r[rt]: nxt = u(npc + (simm << 2))
            elif op == 5:
                if r[rs] != r[rt]: nxt = u(npc + (simm << 2))
            elif op == 6:
                if s32(r[rs]) <= 0: nxt = u(npc + (simm << 2))
            elif op == 7:
                if s32(r[rs]) > 0: nxt = u(npc + (simm << 2))
            elif op == 9: r[rt] = u(r[rs] + simm)
            elif op == 0xa: r[rt] = int(s32(r[rs]) < simm)
            elif op == 0xb: r[rt] = int(r[rs] < u(simm))
            elif op == 0xc: r[rt] = r[rs] & imm
            elif op == 0xd: r[rt] = r[rs] | imm
            elif op == 0xe: r[rt] = r[rs] ^ imm
            elif op == 0xf: r[rt] = imm << 16
            elif op == 0x23: r[rt] = m.r32(u(r[rs] + simm))
            elif op == 0x24: r[rt] = m.rb(u(r[rs] + simm))
            elif op == 0x20: v = m.rb(u(r[rs] + simm)); r[rt] = u(v - 0x100 if v & 0x80 else v)
            elif op == 0x2b: m.w32(u(r[rs] + simm), r[rt])
            elif op == 0x28: m.wb(u(r[rs] + simm), r[rt])
            else: raise ValueError(f'{pc:#x}: {w:#010x}')
            pc, npc = npc, nxt
        raise RuntimeError('no exit')


class World:
    """A directory as parse_dir_by_path leaves it, the libc calls, and handle_cue modelled on the stock one."""
    def __init__(self, img, sheets, f18=True):
        c = self.c = Cpu(img)
        self.f18 = f18
        self.sheets = sheets             # full sheet path -> [(title, audio file name)]; [] = invalid sheet
        self.parse_calls, self.cue_calls, self.added, self.rm_calls = [], [], [], []
        self.lists = {}
        m = c.m
        st = c.stubs
        A = lambda k: c.r[4 + k]
        st[STRLEN] = lambda c: len(m.cstr(A(0)).encode('latin-1'))
        def strrchr(c):
            s, ch = m.cstr(A(0)), chr(A(1))
            k = s.rfind(ch); return 0 if k < 0 else A(0) + k
        st[STRRCHR] = strrchr
        cmp = lambda x, y: (x > y) - (x < y)
        st[STRCMP] = lambda c: cmp(m.cstr(A(0)), m.cstr(A(1)))
        st[STRCASECMP] = lambda c: cmp(m.cstr(A(0)).lower(), m.cstr(A(1)).lower())
        st[MALLOC] = lambda c: c.alloc(A(0))
        st[CALLOC] = lambda c: c.alloc(A(0) * A(1))
        st[FREE] = lambda c: c.free(A(0))
        def memcpy(c):
            for k in range(A(2)): m.wb(A(0) + k, m.rb(A(1) + k))
            return A(0)
        st[MEMCPY] = memcpy
        st[STRDUP] = lambda c: c.strdup(m.cstr(A(0)))
        def strcpy(c): m.wstr(A(0), m.cstr(A(1))); return A(0)
        st[STRCPY] = strcpy
        def safe_release(c):
            p = A(0); c.free(m.r32(p)); m.w32(p, 0)
        st[SAFE_RELEASE] = safe_release
        def copy_str(c):
            p = A(0); c.free(m.r32(p)); m.w32(p, c.strdup(m.cstr(A(1))))
        st[COPY_STR] = copy_str
        def free_cue_info(c):
            a = A(0); c.free(m.r32(a + 0)); c.free(m.r32(a + 0x10)); c.free(a)
        st[FREE_CUE_INFO] = free_cue_info
        st[GET_DIRS] = lambda c: self.lists['dirs']
        st[GET_M3US] = lambda c: self.lists['m3us']
        st[GET_FILES] = lambda c: self.lists['files']
        st[GET_CUES] = lambda c: self.lists['cues']
        st[GET_ISO] = lambda c: 0
        st[HANDLE_ISO] = lambda c: 0
        st[PARSE] = self.parse
        st[HANDLE_CUE] = self.handle_cue
        def add_file(c):
            node = A(0); self.added.append((m.cstr(m.r32(node) + 2), m.cstr(m.r32(node + 4)))); return 0
        st[ADD_FILE] = add_file
        st[0x47226c] = lambda c: 0       # find_win_by_id (do_click tail)
        def sprintf(c):                  # %s and %d (%02d) only (F20's "%02d " in a combined image)
            fmt, args, out = m.cstr(A(1)), [A(2), A(3)], ''
            k = 0
            for part in re.split(r'(%0?\d*[sd])', fmt):
                if part.startswith('%'):
                    v = args[k]; k += 1
                    out += m.cstr(v) if part.endswith('s') else part % (v - (1 << 32) if v & 0x80000000 else v)
                else:
                    out += part
            m.wstr(A(0), out); return len(out)
        st[0xac6c30] = sprintf

    def dir_listing(self, d, dirs, m3us, files, cues):
        """Provider lists for directory d (nodes as parse_dir_by_path builds them)."""
        c, m = self.c, self.c.m
        def mk(names, dtype, cat):
            head, prev = 0, None
            for n in names:
                node = c.alloc(0x2c); buf = c.alloc(0x202)
                m.wb(buf, dtype); m.wb(buf + 1, cat); m.wstr(buf + 2, n)
                m.w32(node, buf); m.w32(node + 4, c.strdup(d)); m.w32(node + 0x28, (ord(n[0].lower()) << 16) | 0x6161)
                if prev: m.w32(prev + 0x1c, node)
                else: head = node
                prev = node
            return head
        self.dir = d
        self.lists = dict(dirs=mk(dirs, 4, 4), m3us=mk(m3us, 10, 1), files=mk(files, 8, 0), cues=mk(cues, 8, 2))
        self.counts = (len(dirs) + len(m3us) + len(files), len(cues))

    def parse(self, c):
        path = c.m.cstr(c.r[4]); self.parse_calls.append(path)
        regular, ncue = self.counts
        c.m.w32(c.r[5], 0); c.m.w32(c.r[6], ncue)
        return regular + ncue if path == self.dir else -1

    def handle_cue(self, c):
        m = c.m
        head, ins, rm, stop = c.r[4], c.r[5], c.r[6], c.r[7]
        ctx = m.r32(c.r[29] + 0x10)
        kind = {(INS_Q, RM_AUDIO, 0): 'browser', (CUE_TO_LIST, PL_RM, 0): 'playlist',
                (LABELS.get('f19_ins'), LABELS.get('f19_norm'), LABELS.get('f19_stop')): 'f19dir',
                (LABELS.get('f19_collect'), LABELS.get('f19_norm'), 0): 'f19add'}.get((ins, rm, stop))
        assert kind, (hex(ins), hex(rm), hex(stop))
        if kind == 'playlist':
            assert ctx == 0
        node, count, covered, sheets = head, 0, set(), []
        while node:
            if stop and c.call(stop) != 0:
                break
            name, d = m.cstr(m.r32(node) + 2), m.cstr(m.r32(node + 4))
            sheets.append(name)
            ent = self.sheets.get(d + name, [])
            if self.f18 and covered & {x[1] for x in ent}:
                ent = []                                   # F18: a sheet covering an already covered file is rejected
            for k, x in enumerate(ent):
                title, audio = x[0], x[1]
                track = x[2] if len(x) > 2 else k + 1
                e = c.alloc(0x2c); buf = c.alloc(0x202)
                m.wb(buf, 8); m.wb(buf + 1, 0); m.wstr(buf + 2, title)
                cue = c.alloc(0x20); m.w32(cue, c.strdup(title)); m.w32(cue + 0x10, c.strdup(d + audio))
                m.w32(cue + 0x14, track); m.w32(cue + 0x18, 1000 * k); m.w32(cue + 0x1c, 1000)
                m.w32(e, buf); m.wb(e + 8, 1); m.w32(e + 0x14, cue)
                c.call(ins, e, ctx)                       # stock insert_cue_to_file_queue / cue_to_list
                covered.add(audio); count += 1
            node = m.r32(node + 0x1c)
        self.cue_calls.append(sheets)
        if kind == 'f19dir':
            self.rm_calls.append(c.call(rm, 0, ctx))      # f19_norm: the remove callback removes nothing
        elif kind == 'f19add':
            if count:                                      # handle_cue: rm(list, count, ctx) when entries were made
                assert c.call(rm, 0, count, ctx) == 0
        elif count and kind == 'playlist':                 # parse_dir_files' rm_audio_file, modelled
            ls = m.r32(LIST_SERVICE)
            link = ls + 0x60
            while m.r32(link):
                n = m.r32(link)
                if m.rb(n + 8) != 1 and m.cstr(m.r32(n) + 2) in covered:
                    nx, pv = m.r32(n + 0x1c), m.r32(n + 0x20)
                    if nx: m.w32(nx + 0x20, pv)
                    else: m.w32(ls + 0x64, pv)
                    m.w32(pv, nx)
                    c.free(m.r32(n + 4)); c.free(m.r32(n)); c.free(n)
                else:
                    link = n + 0x1c
        elif count:                                        # remove_audio_file, modelled
            link = ctx + 0xe0
            while m.r32(link):
                n = m.r32(link)
                if m.rb(n + 8) != 1 and m.cstr(m.r32(n) + 2) in covered:
                    nx, pv = m.r32(n + 0x1c), m.r32(n + 0x20)
                    if nx: m.w32(nx + 0x20, pv)
                    else: m.w32(ctx + 0xe4, pv)
                    m.w32(pv, nx)
                    c.free(m.r32(n + 4)); c.free(m.r32(n)); c.free(n)
                else:
                    link = n + 0x1c
            m.w32(ctx + 0xec, m.r32(ctx + 0xec) + 1)
        return count

    def new_ds(self):
        c = self.c
        ds = c.alloc(0x50); data = c.alloc(0x140)
        c.m.w32(ds + 0x44, data); c.m.w32(data + 0xe4, data + 0xe0)
        return ds, data

    def rows(self, data):
        m, out, link, n = self.c.m, [], self.c.m.r32(data + 0xe0), 0
        prev_link = data + 0xe0
        while link:
            assert m.r32(link + 0x20) == prev_link, 'broken prev link'
            buf = m.r32(link)
            d = m.r32(link + 4)
            out.append((m.rb(buf), m.rb(buf + 1), m.cstr(buf + 2), m.cstr(d) if d else None, m.rb(link + 8)))
            assert m.r32(link + 0x24) == n
            prev_link = link + 0x1c; link = m.r32(link + 0x1c); n += 1
        assert m.r32(data + 0xe4) == prev_link, 'broken tail'
        assert m.r32(data + 0xf0) == n
        return out


class PlayWorld(World):
    """The play list side: the real parse_dir_files / r_parse_dir_files / add_file over a modelled card
    (opendir/readdir), with sqlite, logging, locking and playback stubbed; handle_cue modelled as in World."""
    def __init__(self, img, sheets, fs, f18=True):
        super().__init__(img, sheets, f18)
        c, m, st = self.c, self.c.m, self.c.stubs
        A = lambda k: c.r[4 + k]
        del st[ADD_FILE]                                   # the real add_file here
        self.fs, self.dirs, self.img_keys, self.opened = fs, {}, [], []
        for a in (0x475514, 0x476010, 0x7e1c5c, 0x477180, 0x7d2d3c, 0x439fb8, 0x45cde4, 0x51f7cc,
                  0xac8520, 0xac7be0, 0xac7ba0, 0xac7d90, 0x520b80, 0x54ad98, 0x45c934, 0x54afd8, 0x45c988,
                  0x44e1d0, 0x45539c, 0x4573bc, 0x449708, 0x4615a0, 0x4cc834, 0x4c1c2c, 0x4cb634, 0x437520, 0x4c5dd0):
            st[a] = lambda c: 0
        tm = c.alloc(0x40)
        st[0x531c04] = lambda c: tm                       # get_cur_date
        def file_filter(c):                                # modelled: its extension table is in .data
            d = A(0); name = m.cstr(d + 0x13); ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
            if name.startswith('.'): return 7
            if m.rb(d + 0x12) == 4: return 4
            return {'cue': 2, 'm3u': 1, 'jpg': 3, 'png': 3, 'iso': 5, 'flac': 0, 'mp3': 0, 'wav': 0}.get(ext, 7)
        st[0x537824] = file_filter
        st[0x51e3c0] = lambda c: m.rb(A(0)) << 16          # get_sort_code
        st[0x4374bc] = lambda c: len(self.playlist())      # count_file
        def opendir(c):
            path = m.cstr(A(0)); self.opened.append(path)
            if path not in self.fs: return 0
            h = c.alloc(8); self.dirs[h] = list(self.fs[path]); return h
        def readdir(c):
            ents = self.dirs[A(0)]
            if not ents: return 0
            name, dt = ents.pop(0)
            d = c.alloc(0x120); m.wb(d + 0x12, dt); m.wstr(d + 0x13, name); return d
        st[0xac75b0] = opendir; st[0xac7770] = readdir; st[0xac7b80] = lambda c: 0
        def itim(c): self.img_keys.append((m.cstr(A(1)), m.cstr(A(0) + 0x13))); return 0
        st[0x436b70] = itim                                # insert_to_img_map(dirent, directory key)
        def realloc(c):
            n = c.alloc(A(1))
            if A(0):
                old = m.cstr(A(0)).encode('latin-1')[:A(1)]
                for k, b in enumerate(old): m.wb(n + k, b)
                c.free(A(0))
            return n
        st[0xac6ed0] = realloc
        def strncpy(c):
            src = m.cstr(A(1)).encode('latin-1')
            for k in range(A(2)): m.wb(A(0) + k, src[k] if k < len(src) else 0)
            return A(0)
        st[STRNCPY] = strncpy
        def memset(c):
            for k in range(A(2)): m.wb(A(0) + k, A(1))
            return A(0)
        st[0xac7100] = memset
        def sprintf(c):
            fmt, args, out = m.cstr(A(1)), [A(2), A(3)], ''
            k = 0
            for part in re.split(r'(%0?\d*[sd])', fmt):
                if part.startswith('%'):
                    v = args[k]; k += 1
                    out += m.cstr(v) if part.endswith('s') else part % (v - (1 << 32) if v & 0x80000000 else v)
                else:
                    out += part
            m.wstr(A(0), out); return len(out)
        st[0xac6c30] = sprintf
        ls = c.alloc(0x120)
        for h in (0x50, 0x58, 0x60, 0x68, 0x70, 0x88):
            m.w32(ls + h + 4, ls + h)
        m.w32(LIST_SERVICE, ls)
        self.ls = ls

    def playlist(self):
        m, out, n = self.c.m, [], self.c.m.r32(self.ls + 0x60)
        while n:
            cue = m.r32(n + 0x14)
            out.append((m.cstr(m.r32(n) + 2), m.rb(n + 8), m.cstr(m.r32(cue + 0x10)) if m.rb(n + 8) else
                        m.cstr(m.r32(n + 4))))
            n = m.r32(n + 0x1c)
        return out

    def node(self, name, d, cue=None):
        """A browser row for add_file: a plain file (cue None) or a cue entry (title, audio path, track, start)."""
        c, m = self.c, self.c.m
        n = c.alloc(0x2c); buf = c.alloc(0x202); m.wb(buf, 8); m.wstr(buf + 2, name); m.w32(n, buf)
        m.w32(n + 4, c.strdup(d))
        if cue:
            q = c.alloc(0x20); m.w32(q, c.strdup(cue[0])); m.w32(q + 0x10, c.strdup(cue[1]))
            m.w32(q + 0x14, cue[2]); m.w32(q + 0x18, cue[3]); m.w32(q + 0x1c, 1000)
            m.wb(n + 8, 1); m.w32(n + 0x14, q)
        return n

    def tap(self, name, d, cue=None):
        """add_file(row) -> (return value, play list, current item name, list_service+0xc, HAVE)."""
        m = self.c.m
        n0 = len(self.parse_calls)
        v = self.c.call(ADD_FILE, self.node(name, d, cue))
        cur = m.r32(self.ls + 0x18)
        return dict(ret=v - (1 << 32) if v & 0x80000000 else v, list=self.playlist(),
                    cur=m.cstr(m.r32(cur) + 2) if cur else None, dir=m.cstr(m.r32(self.ls + 0xc)),
                    have=m.r32(HAVE))


LIST_SERVICE = 0xaf1140         # the play list service pointer (.data/.bss, writable)
ROOT_LITERAL = 0xa1b150         # '/mnt/sd_0/' in .rodata: show_file_browser_win_ex loads it at the first open


def run_load(img, sheets, path, d, dirs, m3us, files, cues, f18=True, path_va=0x7f000000):
    w = World(img, sheets, f18)
    w.dir_listing(d, dirs, m3us, files, cues)
    provider = set(w.c.live)
    ds, data = w.new_ds()
    owned = set(w.c.live)
    if path_va == ROOT_LITERAL:
        assert w.c.m.cstr(path_va) == path
    else:
        w.c.m.wstr(path_va, path)
    v = w.c.call(LOAD, ds, path_va)
    assert w.c.m.cstr(path_va) == path, 'path not restored'
    rows = w.rows(data)
    res = dict(ret=v, rows=rows, rm_calls=w.rm_calls, folders=w.c.m.r32(data + 0x134), removed=w.c.m.r32(data + 0xec), parse=w.parse_calls, cue_calls=w.cue_calls,
               cur=w.c.m.cstr(w.c.m.r32(data + 0xe8)) if w.c.m.r32(data + 0xe8) else None)
    # every node of the queue is freed by the stock sds_unload_data: nothing leaks
    w.c.call(UNLOAD, ds, 0)
    left = set(w.c.live) - owned - {w.c.m.r32(data + 0xe8)}
    assert not left, f'leak: {len(left)} blocks'
    assert provider <= set(w.c.live), 'a provider node was freed'
    # the cue list is still linked as before
    names, node = [], w.lists['cues']
    while node: names.append(w.c.m.cstr(w.c.m.r32(node) + 2)); node = w.c.m.r32(node + 0x1c)
    assert names == cues, names
    return res


LABELS = {}


def emulate_all(stock, img, labels):
    LABELS.update(labels)
    D = '/mnt/sd_0/Albums/'
    sheets = {D + 'Elva - Quiet Fires.cue': [('01 Amber Entrance', 'Elva.flac'), ('02 Master of Motion', 'Elva.flac'),
                                               ('03 The Afterglow', 'Elva.flac')],
              D + 'Broken.cue': [],                                                    # names a missing .wav
              D + 'Gazel.cue': [('01 Gel', 'Gazel 01.flac'), ('02 Kalk', 'Gazel 02.flac')]}
    listing = dict(d=D, dirs=['Bonus', 'Scans'], m3us=['mix.m3u'],
                   files=['Elva.flac', 'Gazel 01.flac', 'Gazel 02.flac', 'Zebra.mp3', 'cover.jpg'],
                   cues=['Elva - Quiet Fires.cue', 'Broken.cue', 'Gazel.cue'])

    # F19 off: stock listing
    s = run_load(stock, sheets, D, **listing)
    print('stock directory listing (F19 off):')
    for r in s['rows']: print('   ', r)
    stock_rows = [r[2] for r in s['rows']]
    assert stock_rows == ['Bonus', 'Scans', 'mix.m3u', 'Zebra.mp3', 'cover.jpg', '01 Amber Entrance',
                          '02 Master of Motion', '03 The Afterglow', '01 Gel', '02 Kalk'], stock_rows

    # F19 on: directory
    f = run_load(img, sheets, D, **listing)
    print('F19 directory listing:')
    for r in f['rows']: print('   ', r)
    assert [(r[0], r[1], r[2], r[4]) for r in f['rows']] == [
        (4, 4, 'Bonus', 0), (4, 4, 'Scans', 0), (10, 1, 'mix.m3u', 0),
        (4, 4, 'Elva - Quiet Fires.cue', 0), (4, 4, 'Gazel.cue', 0),
        (8, 0, 'Elva.flac', 0), (8, 0, 'Gazel 01.flac', 0), (8, 0, 'Gazel 02.flac', 0),
        (8, 0, 'Zebra.mp3', 0), (8, 0, 'cover.jpg', 0)], f['rows']
    assert f['rm_calls'] == [0]            # f19_norm: the covered files stay rows
    assert all(r[3] == D for r in f['rows'])
    assert f['folders'] == 5 and f['ret'] == s['ret'] == 0 and f['cur'] == D
    assert s['removed'] == 1 and f['removed'] == 0      # stock: +1 per load, never reset; F19 keeps it
    assert f['parse'] == [D] and f['cue_calls'] == [['Elva - Quiet Fires.cue', 'Broken.cue', 'Gazel.cue']]
    # a second sheet for the same image ("Single WAV File" sheet saved twice, as on the owner's card)
    dup = dict(sheets); dup[D + 'Elva - Quiet Fires_flac.cue'] = sheets[D + 'Elva - Quiet Fires.cue']
    ld = dict(listing); ld['cues'] = ['Elva - Quiet Fires.cue', 'Elva - Quiet Fires_flac.cue', 'Gazel.cue']
    for f18, want in ((True, ['Elva - Quiet Fires.cue', 'Gazel.cue']),
                      (False, ['Elva - Quiet Fires.cue', 'Elva - Quiet Fires_flac.cue', 'Gazel.cue'])):
        r = run_load(img, dup, D, f18=f18, **ld)
        assert [x[2] for x in r['rows'] if x[2].endswith('.cue')] == want, r['rows']
        assert [x[2] for x in r['rows'] if not x[2].endswith('.cue')][3:] == ['Elva.flac', 'Gazel 01.flac',
                                                                             'Gazel 02.flac', 'Zebra.mp3', 'cover.jpg']
    r = run_load(img, sheets, D, **dict(listing, cues=[]))
    assert [x[2] for x in r['rows']] == ['Bonus', 'Scans', 'mix.m3u', 'Elva.flac', 'Gazel 01.flac', 'Gazel 02.flac',
                                         'Zebra.mp3', 'cover.jpg'] and r['cue_calls'] == []
    print('  rows: folders, M3U, one folder row per valid sheet, then every plain file (covered audio files included);'
          ' invalid sheet no row;'
          ' entries freed; prev/tail links and indices consistent; no leak after sds_unload_data')

    # F19 on: a sheet
    for p in (D + 'Elva - Quiet Fires.cue/', D + 'Elva - Quiet Fires.CUE/'):
        sh = dict(sheets); sh[D + 'Elva - Quiet Fires.CUE'] = sheets[D + 'Elva - Quiet Fires.cue']
        lst = dict(listing); lst['cues'] = [p[len(D):-1], 'Broken.cue', 'Gazel.cue']
        e = run_load(img, sh, p, **lst)
        assert e['parse'] == [D], e['parse']
        assert [(r[0], r[2], r[3], r[4]) for r in e['rows']] == [(8, '01 Amber Entrance', None, 1),
                                                                 (8, '02 Master of Motion', None, 1),
                                                                 (8, '03 The Afterglow', None, 1)], e['rows']
        assert e['cue_calls'] == [[p[len(D):-1]]] and e['ret'] == 0 and e['cur'] == p and e['folders'] == 0
    g = run_load(img, sheets, D + 'Gazel.cue/', **listing)
    assert [r[2] for r in g['rows']] == ['01 Gel', '02 Kalk'] and g['cue_calls'] == [['Gazel.cue']]
    b = run_load(img, sheets, D + 'Broken.cue/', **listing)
    assert b['rows'] == [] and b['cue_calls'] == [['Broken.cue']] and b['ret'] == 0
    n = run_load(img, sheets, D + 'Gone.cue/', **listing)
    assert n['rows'] == [] and n['cue_calls'] == [] and n['ret'] == 0
    print('F19 sheet view: the sheet\'s entries only (any case of .cue), parent directory parsed, path restored; '
          'invalid or missing sheet: empty list')

    # plain directories whose names contain dots, and the root
    for d in ('/mnt/sd_0/', '/mnt/sd_0/Vol.1/', '/mnt/sd_0/x.cue.d/', '/mnt/sd_0/a.cuex/'):
        lst = dict(listing); lst['d'] = d
        sh = {d + k[len(D):]: v for k, v in sheets.items()}
        r = run_load(img, sh, d, **lst)
        assert r['parse'] == [d] and [x[2] for x in r['rows']][3:5] == ['Elva - Quiet Fires.cue', 'Gazel.cue'], r
    print('plain directories (root, dots in names) listed as directories')

    # the first open of the browser: sds_load_data(ds, "/mnt/sd_0/") with the string literal in the read-only
    # segment (show_file_browser_win_ex 0x5e05f4); the card root with folders and a sheet, F18 on and off
    R0 = '/mnt/sd_0/'
    root = dict(d=R0, dirs=['Mixed', 'Stoner1'], m3us=[], files=['Album.flac', 'x.mp3'], cues=['Album.cue'])
    rsh = {R0 + 'Album.cue': [('01 One', 'Album.flac'), ('02 Two', 'Album.flac')]}
    for f18 in (True, False):
        r = run_load(img, rsh, R0, path_va=ROOT_LITERAL, f18=f18, **root)
        assert [x[2] for x in r['rows']] == ['Mixed', 'Stoner1', 'Album.cue', 'Album.flac', 'x.mp3'] and r['ret'] == 0
        r = run_load(img, rsh, R0, path_va=ROOT_LITERAL, f18=f18, **dict(root, cues=[]))
        assert [x[2] for x in r['rows']] == ['Mixed', 'Stoner1', 'Album.flac', 'x.mp3']
    s0 = run_load(stock, rsh, R0, path_va=ROOT_LITERAL, **root)
    print('first open (root literal in .rodata), F18 on and off: no store into the read-only segment; rows',
          [x[2] for x in r['rows']])
    # the check above has teeth: the emulator refuses a store into the literal, as the device does
    try:
        World(img, {}).c.m.wb(ROOT_LITERAL + 9, 0)
        raise AssertionError('a store into the read-only segment did not fault')
    except WriteFault as x:
        print(f'a store into the trailing "/" of that literal ({x.args[0]:#x}) raises WriteFault (SIGSEGV on the device)')

    # do_click on a cue entry: add_file gets data+0xe8 itself (the sheet path on a sheet page), no buffer
    for cur, want in ((D + 'Gazel.cue/', D + 'Gazel.cue/'), (D, D)):
        w = World(img, {})
        c, m = w.c, w.c.m
        ds, data = w.new_ds()
        m.w32(data + 0xe8, c.strdup(cur))
        FPV = 0x7fd00000
        before = len(c.live)
        for tap in range(3):
            node = c.alloc(0x2c); buf = c.alloc(0x202); m.wb(buf, 8); m.wstr(buf + 2, '01 Gel'); m.w32(node, buf)
            m.wb(node + 8, 1)
            item = c.alloc(0x14); m.w32(item, node)
            m.w32(FPV + 0x3c, item); m.w32(FPV + 0x78, node); m.w32(FPV + 0x7c, data)
            c.r[29] = c.r[30] = FPV; c.r[16:24] = list(range(0x1000, 0x1008)); c.r[31] = 0
            assert c.run(0x5e92ec, stop=(0x5e9354,)) == 0x5e9354
            assert c.r[30] == FPV and c.r[29] == FPV and c.r[16:24] == list(range(0x1000, 0x1008))
            assert m.r32(node + 4) == 0 and w.added[-1] == ('01 Gel', want), w.added
        assert len(c.live) == before + 9 and m.r32(HAVE) == 0         # no F19 allocation
        assert m.cstr(m.r32(data + 0xe8)) == cur
    print('do_click on a cue entry: add_file gets data+0xe8 (the sheet path on a sheet page); nothing allocated')

    # f19_dircmp
    w = World(img, {})
    c, m = w.c, w.c.m
    fn = labels['f19_dircmp']
    for cur, play, eq in ((D + 'Gazel.cue/', D, True), (D, D, True), (D + 'Gazel.cue/', '/mnt/sd_0/Other/', False),
                          (D, D + 'Gazel.cue/', False), ('/mnt/sd_0/', '/mnt/sd_0/', True)):
        m.wstr(0x7f000000, cur); m.wstr(0x7f001000, play)
        v = c.call(fn, 0x7f000000, 0x7f001000)
        assert (v == 0) == eq and m.cstr(0x7f000000) == cur, (cur, play, v)
    print('f19_dircmp: a sheet view compares its directory; strings unchanged')

    emulate_playlist(stock, img, labels)


def emulate_playlist(stock, img, labels):
    """The play lists: the real parse_dir_files, r_parse_dir_files and add_file."""
    D = '/mnt/sd_0/Albums/'
    E, G = D + 'Elva - Quiet Fires.cue', D + 'Gazel.cue'
    sheets = {E: [('Amber Entrance', 'Elva.flac'), ('Master of Motion', 'Elva.flac'), ('The Afterglow', 'Elva.flac')],
              D + 'Broken.cue': [],
              G: [('Gel', 'Gazel 01.flac'), ('Kalk', 'Gazel 02.flac')]}
    fs = {D: [('Bonus', 4), ('Elva.flac', 8), ('Elva - Quiet Fires.cue', 8), ('Broken.cue', 8), ('Gazel.cue', 8),
              ('Gazel 01.flac', 8), ('Gazel 02.flac', 8), ('Zebra.mp3', 8), ('cover.jpg', 8), ('mix.m3u', 8)],
          D + 'Bonus/': [('b.mp3', 8)]}
    plain = ['Elva.flac', 'Gazel 01.flac', 'Gazel 02.flac', 'Zebra.mp3']
    ent = lambda sh, k: (sheets[sh][k][0], D + sheets[sh][k][1], k + 1, 1000 * k)

    def once(lst):                         # music never twice: no file both as a plain item and through entries
        files = [x[0] for x in lst if not x[1]]
        covered = {x[2].rsplit('/', 1)[1] for x in lst if x[1]}
        assert not set(files) & covered and len(files) == len(set(files)), lst

    for f18 in (True, False):
        w = PlayWorld(img, sheets, fs, f18)
        # 1. a covered audio file tapped in the directory page (fresh play list service)
        r = w.tap('Elva.flac', D)
        assert r['ret'] == 0 and r['cur'] == 'Elva.flac' and [x[0] for x in r['list']] == plain and r['dir'] == D, r
        assert r['have'] == 0 and w.cue_calls == [] and all(x[1] == 0 for x in r['list']); once(r['list'])
        assert {k for k, _ in w.img_keys} == {D}
        # 2. entry 2 of the Elva sheet page, with the directory's list in place (cue branch, reparse)
        r = w.tap('Master of Motion', E + '/', ent(E, 1))
        assert r['ret'] == 0 and r['cur'] == 'Master of Motion' and r['dir'] == E + '/', r
        assert [x[0] for x in r['list']] == [t for t, _ in sheets[E]] and all(x[1] for x in r['list']), r
        assert r['have'] == 2 and w.cue_calls[-1] == ['Elva - Quiet Fires.cue']; once(r['list'])
        assert w.opened[-1] == D and {k for k, _ in w.img_keys} == {D}        # opendir and the cover map: "<dir>/"
        # 3. entry 3 of the same sheet: the list in place is reused (no parse)
        n = len(w.opened)
        r = w.tap('The Afterglow', E + '/', ent(E, 2))
        assert r['ret'] == 0 and r['cur'] == 'The Afterglow' and len(w.opened) == n, r
        # 4. back in the directory page, the covered file again: plain list, found
        r = w.tap('Elva.flac', D)
        assert r['ret'] == 0 and r['cur'] == 'Elva.flac' and [x[0] for x in r['list']] == plain and r['have'] == 0, r
        # 5. the Gazel sheet ("Multiple WAV Files"), entry 1
        r = w.tap('Gel', G + '/', ent(G, 0))
        assert r['ret'] == 0 and r['cur'] == 'Gel' and [x[0] for x in r['list']] == ['Gel', 'Kalk'], r
        # 6. a cue entry with a plain directory (resume of a cue entry, other add_file callers): the stock list
        r = w.tap('Elva.flac', D)
        r = w.tap('Kalk', D, ent(G, 1))
        assert r['ret'] == 0 and r['cur'] == 'Kalk' and r['have'] == 1, r
        assert [x[0] for x in r['list']] == ['Zebra.mp3', 'Amber Entrance', 'Master of Motion', 'The Afterglow',
                                             'Gel', 'Kalk'], r['list']
        once(r['list'])
        # ... then a covered file in the same directory: the kinds differ, so the plain list is parsed again
        r = w.tap('Gazel 02.flac', D)
        assert r['ret'] == 0 and r['cur'] == 'Gazel 02.flac' and [x[0] for x in r['list']] == plain, r
        # 7. fresh service, an entry tapped first (add_file's first branch: parse node+4 = the sheet path)
        w2 = PlayWorld(img, sheets, fs, f18)
        r = w2.tap('Kalk', G + '/', ent(G, 1))
        assert r['ret'] == 0 and r['cur'] == 'Kalk' and [x[0] for x in r['list']] == ['Gel', 'Kalk'], r
        # 8. r_parse_dir_files (prev_search): sheet path and directory
        m = w2.c.m
        w2.c.m.wstr(0x7f000000, G + '/'); w2.c.call(RPDF, 0x7f000000, 1, 1)
        assert [x[0] for x in w2.playlist()] == ['Gel', 'Kalk'] and m.cstr(0x7f000000) == G + '/'
        w2.c.m.wstr(0x7f000000, D); w2.c.call(RPDF, 0x7f000000, 1, 1)
        assert [x[0] for x in w2.playlist()] == plain and m.r32(HAVE) == 0
    print('play lists (real add_file, parse_dir_files, r_parse_dir_files; F18 rule on and off):')
    print('  covered file tapped in a directory -> plain files only, found; sheet entry -> that sheet\'s entries only, '
          'found, list_service+0xc = the sheet path; same sheet again -> no parse; back to a covered file -> plain list;')
    print('  cue entry with a plain directory (resume) -> stock list, then a covered file -> plain list again; '
          'opendir and the cover map always get "<dir>/"; music never twice')

    # the read-only root literal handed to parse_dir_files (through-dir walk passes heap strings; checked anyway)
    w3 = PlayWorld(img, {}, {'/mnt/sd_0/': [('a.mp3', 8), ('Album', 4)]})
    w3.c.call(PDF, ROOT_LITERAL, 1, 1)
    assert [x[0] for x in w3.playlist()] == ['a.mp3']
    print('parse_dir_files("/mnt/sd_0/" literal in .rodata): no store into the read-only segment')

    # F19 off for comparison: the stock list hides the covered file, so tapping it would not be found
    w4 = PlayWorld(stock, sheets, fs)
    r = w4.tap('Zebra.mp3', D)
    assert [x[0] for x in r['list']] == ['Zebra.mp3', 'Amber Entrance', 'Master of Motion', 'The Afterglow', 'Gel',
                                         'Kalk'] and r['cur'] == 'Zebra.mp3', r
    r = w4.tap('Elva.flac', D)
    assert r['ret'] == -1 and r['cur'] is None, r
    print('stock (F19 off): directory list = uncovered files + entries; a covered file is not in it (add file error) '
          '- why F19 gives a directory the plain list')


# ---------------------------------------------------------------- emulation: mark mode and locate

class ActionWorld(World):
    """The file browser's mark mode: the real create_storage_song_data_set, sds_load_data, sds_do_mark, data_get_is_dir,
    sds_do_add_love / sds_do_add_list (and F19's wrappers), sds_get_update_position and the key building of
    file_browser_update_display_path; the favourites and play list database, logging and playback modelled."""
    def __init__(self, img, sheets, f18=True):
        super().__init__(img, sheets, f18)
        c, m, st = self.c, self.c.m, self.c.stubs
        A = lambda k: c.r[4 + k]
        self.likes, self.plist, self.listrec = [], set(), []
        self.like_keys = set()
        for a in (0x5e8480,                                   # load_list_image
                  0x475018, 0x476130, 0x45c934, 0x45c988,     # get_db, release_db, lock / unlock_play_list
                  0xac8520, 0xac7be0, 0xac7ba0, 0xac7d90, 0x520b80):   # logging
            st[a] = lambda c: 0
        self.play_status = 0
        st[0x4c2750] = lambda c: self.play_status             # get_play_status
        st[0x68a308] = lambda c: 1                            # check_sd_device
        tm = c.alloc(0x40)
        st[0x531c04] = lambda c: tm                           # get_cur_date
        def memset(c):
            for k in range(A(2)): m.wb(A(0) + k, A(1))
            return A(0)
        st[0xac7100] = memset
        def decode(c):                                        # decode_song_info_by_path(path, &info): audio files only
            path = m.cstr(A(0))
            if path.rsplit('.', 1)[-1].lower() not in ('flac', 'mp3', 'wav'): return -1
            info = c.alloc(0x40); m.w32(info + 0x18, c.strdup('Tag ' + path.rsplit('/', 1)[1])); m.w32(A(1), info)
            return 0
        st[0x53ffec] = decode
        def release_info(c):
            c.free(m.r32(A(0) + 0x18)); m.w32(A(0) + 0x18, 0); return 0
        st[0x4ab200] = release_info
        sp16 = lambda: m.r32(c.r[29] + 0x10)
        def check_like(c):                                    # check_like_song(path, iso, cue, start (64-bit, stack))
            return int((m.cstr(A(0)), A(2), A(1), sp16() if (A(1) or A(2)) else 0) in self.like_keys)
        st[0x47e734] = check_like
        def rec(r):
            g = lambda o: m.cstr(m.r32(r + o)) if m.r32(r + o) else None
            return dict(path=g(4), name=g(8), title=g(0xc), track=m.r32(r + 0x20), cue=m.r32(r + 0x24),
                        iso=m.r32(r + 0x28), start=m.r32(r + 0x30), dur=m.r32(r + 0x38))
        def add_like(c):                                      # pitch_add_likes(record, 1) -> 1 = added
            assert A(1) == 1
            x = rec(A(0)); self.likes.append(x)
            self.like_keys.add((x['path'], x['cue'], x['iso'], x['start'] if x['cue'] or x['iso'] else 0))
            return 1
        st[0x47f030] = add_like
        def check_list(c):                                    # check_list_song_exist(list, path, cue, iso, start)
            return int((A(0), m.cstr(A(1)), A(2), A(3), sp16() if (A(2) or A(3)) else 0) in self.plist)
        st[0x4823d4] = check_list
        def add_list(c):                                      # add_song_to_list(record, list) -> 0 = added
            x = rec(A(0)); self.listrec.append(x)
            self.plist.add((A(1), x['path'], x['cue'], x['iso'], x['start'] if x['cue'] or x['iso'] else 0)); return 0
        st[0x4812b0] = add_list
        self.ds_hc = 0

    def open(self, path, d, dirs, m3us, files, cues):
        """create_storage_song_data_set (real, with the patched pointers) and sds_load_data(path)."""
        c, m = self.c, self.c.m
        self.dir_listing(d, dirs, m3us, files, cues)
        ds = c.call(CREATE_SDS, 0)
        data = m.r32(ds + 0x44)
        pv = c.strdup(path)
        assert c.call(LOAD, ds, pv) == 0
        return ds, data

    def mark(self, ds, rows):
        for k in rows:
            self.c.call(SDS_DO_MARK, self.c.call(SDS_GET_DATA, ds, k), 1)

    def snapshot(self, ds, data):
        m = self.c.m
        n = m.r32(data + 0xf0); items = m.r32(data + 0xf8)
        return [(m.r32(items + 20 * k), m.r32(items + 20 * k + 4), m.r32(items + 20 * k + 0xc)) for k in range(n)] + \
               [tuple(self.rows(data))]

    def action(self, ds, data, slot, *args):
        """ds->slot(ds, ...) as add_love_work / play_list_add_song_work call it; checks: the real data set unchanged,
        nothing leaked, the callee-saved registers kept (Cpu.call)."""
        c = self.c
        before, live = self.snapshot(ds, data), set(c.live)
        n0 = len(self.cue_calls)
        v = c.call(c.m.r32(ds + slot), ds, *args)
        assert self.snapshot(ds, data) == before, 'the real data set changed'
        leak = set(c.live) - live
        assert not leak, f'leak: {len(leak)} blocks'
        return (v - (1 << 32) if v & 0x80000000 else v), self.cue_calls[n0:]

    def locate_key(self, song_path, cue, start=0, iso=0):
        """file_browser_update_display_path 0x5e0d60..0x5e1138 (the key handed to fslv_update_position_to)."""
        c, m = self.c, self.c.m
        song = c.alloc(0x40)
        m.w32(song, c.strdup(song_path)); m.w32(song + 4, cue); m.w32(song + 8, iso); m.w32(song + 0x30, start)
        c.stubs[0x4c5dd0] = lambda c: song                    # get_playing_song
        FPV = 0x7fd00000
        saved = list(c.r)
        c.r[29] = c.r[30] = FPV; c.r[31] = 0
        assert c.run(0x5e0d60, stop=(0x5e1138,)) == 0x5e1138
        assert c.r[30] == FPV and c.r[29] == FPV
        key = FPV + 0x70
        out = dict(name=m.cstr(m.r32(key)), type=m.r32(key + 4), cue=m.r32(key + 8), iso=m.r32(key + 0xc),
                   start=m.r32(key + 0x10), va=key)
        c.r[:] = saved
        return out


def emulate_mark_locate(stock, img, labels, tag=''):
    """Favourite / add to play list of marked sheet rows, and locate the playing song."""
    LABELS.update(labels)
    D = '/mnt/sd_0/Albums/'
    E, G = 'Elva - Quiet Fires.cue', 'Gazel.cue'
    sheets = {D + E: [('01 Amber Entrance', 'Elva.flac'), ('02 Master of Motion', 'Elva.flac'),
                      ('03 The Afterglow', 'Elva.flac')],
              D + 'Broken.cue': [],
              D + G: [('01 Gel', 'Gazel 01.flac'), ('02 Kalk', 'Gazel 02.flac')]}
    listing = dict(d=D, dirs=['Bonus', 'Scans'], m3us=['mix.m3u'],
                   files=['Elva.flac', 'Gazel 01.flac', 'Gazel 02.flac', 'Zebra.mp3', 'cover.jpg'],
                   cues=[E, 'Broken.cue', G])
    LIST = 0x7e000000                                         # a database play list (opaque to the browser)

    def rowidx(w, data, name):
        return [r[2] for r in w.rows(data)].index(name)

    # the records stock FW1.1.1 stores for the entries (stock listing: entry rows at the end of the directory)
    ref = {}
    for f18 in (True, False):
        w = ActionWorld(stock, sheets, f18)
        ds, data = w.open(D, **listing)
        names = [r[2] for r in w.rows(data)]
        assert names[-5:] == ['01 Amber Entrance', '02 Master of Motion', '03 The Afterglow', '01 Gel', '02 Kalk']
        w.mark(ds, range(len(names) - 5, len(names)))
        assert w.c.call(DATA_GET_IS_DIR, ds) == 0
        v, hc = w.action(ds, data, 0x14)
        assert v == 0 and hc == [] and len(w.likes) == 5
        v, hc = w.action(ds, data, 0x18, LIST)
        assert v == 0 and len(w.listrec) == 5
        ref[f18] = (w.likes, w.listrec)
    print(f'{tag}stock, entry rows marked: favourites and play list records', [x['title'] for x in ref[True][0]])

    for f18 in (True, False):
        w = ActionWorld(img, sheets, f18)
        ds, data = w.open(D, **listing)
        names = [r[2] for r in w.rows(data)]
        assert names == ['Bonus', 'Scans', 'mix.m3u', E, G, 'Elva.flac', 'Gazel 01.flac', 'Gazel 02.flac', 'Zebra.mp3',
                         'cover.jpg'], names
        m = w.c.m
        assert m.r32(ds + 0x14) == labels['f19_add_love'] and m.r32(ds + 0x18) == labels['f19_add_list']
        assert m.r32(data + 0x12c) == labels['f19_isdirmark'] and m.r32(ds + 0x10) in (0x5eb614, 0)
        # A1: the Elva sheet row and Zebra.mp3
        w.mark(ds, [rowidx(w, data, E), rowidx(w, data, 'Zebra.mp3')])
        assert w.c.call(DATA_GET_IS_DIR, ds) == 0, 'a marked sheet row must not count as a folder'
        v, hc = w.action(ds, data, 0x14)
        assert v == 0 and hc == [[E]], (v, hc)
        assert w.likes[:3] == ref[f18][0][:3], (w.likes[:3], ref[f18][0][:3])          # identical to stock's records
        assert w.likes[3]['path'] == D + 'Zebra.mp3' and w.likes[3]['cue'] == 0 and len(w.likes) == 4
        v, hc = w.action(ds, data, 0x18, LIST)
        assert v == 0 and w.listrec[:3] == ref[f18][1][:3] and w.listrec[3]['path'] == D + 'Zebra.mp3'
        # A2: the same again: every item is already there -> -2 ("batch addition failed"), as stock reports duplicates
        v, _ = w.action(ds, data, 0x14)
        assert v == -2 and len(w.likes) == 4, v
        v, _ = w.action(ds, data, 0x18, LIST)
        assert v == -2 and len(w.listrec) == 4, v
        # A3: mark all on this page: the real folders Bonus and Scans block both actions (stock dir_not_support)
        w.c.call(DATA_MARK_ALL, ds, 1)
        assert w.c.call(DATA_GET_IS_DIR, ds) == 1
        # a real folder and a sheet row: still blocked
        w.c.call(DATA_MARK_ALL, ds, 0)
        w.mark(ds, [rowidx(w, data, 'Bonus'), rowidx(w, data, G)])
        assert w.c.call(DATA_GET_IS_DIR, ds) == 1
        w.c.call(DATA_MARK_ALL, ds, 0)
        assert w.c.call(DATA_GET_IS_DIR, ds) == 0

        # A4: a directory without real folders, "mark all": every entry of both sheets, then the files
        w = ActionWorld(img, sheets, f18)
        ds, data = w.open(D, **dict(listing, dirs=[]))
        w.c.call(DATA_MARK_ALL, ds, 1)
        assert w.c.call(DATA_GET_IS_DIR, ds) == 0
        v, hc = w.action(ds, data, 0x14)
        assert hc == [[E], [G]] and v == -1, (v, hc)         # cover.jpg cannot be decoded: some failed, some added
        assert w.likes[:5] == ref[f18][0], 'entries differ from stock'
        assert [x['path'].rsplit('/', 1)[1] for x in w.likes[5:]] == ['Elva.flac', 'Gazel 01.flac', 'Gazel 02.flac',
                                                                       'Zebra.mp3'], w.likes[5:]
        v, hc = w.action(ds, data, 0x18, LIST)
        assert v == -1 and w.listrec[:5] == ref[f18][1]
        # A5: the playing state (stock locks the play list): same result
        w.play_status = 1
        v, _ = w.action(ds, data, 0x14)
        assert v == -2

        # A6: a sheet page: entry rows only; the wrapper takes the stock path (no handle_cue call of its own)
        w = ActionWorld(img, sheets, f18)
        ds, data = w.open(D + G + '/', **listing)
        assert [r[2] for r in w.rows(data)] == ['01 Gel', '02 Kalk']
        w.c.call(DATA_MARK_ALL, ds, 1)
        assert w.c.call(DATA_GET_IS_DIR, ds) == 0
        v, hc = w.action(ds, data, 0x14)
        assert v == 0 and hc == [] and w.likes == ref[f18][0][3:], (hc, w.likes)
        # A7: a real folder named "Live.cue" is taken for a sheet (as when it is entered): no entries -> -2
        w = ActionWorld(img, sheets, f18)
        ds, data = w.open(D, **dict(listing, dirs=['Live.cue']))
        w.mark(ds, [rowidx(w, data, 'Live.cue')])
        assert w.c.call(DATA_GET_IS_DIR, ds) == 0
        v, hc = w.action(ds, data, 0x14)
        assert v == -2 and hc == [['Live.cue']] and w.likes == []
        # A8: the broken sheet has no row; "Album.cue" style short names and case: ".CUE" is a sheet row too
        w = ActionWorld(img, {D + 'X.CUE': sheets[D + E]}, f18)
        ds, data = w.open(D, **dict(listing, dirs=[], cues=['X.CUE']))
        w.mark(ds, [rowidx(w, data, 'X.CUE')])
        v, hc = w.action(ds, data, 0x14)
        assert v == 0 and hc == [['X.CUE']] and len(w.likes) == 3
    print(f'{tag}F19 mark mode (F18 rule on and off): a marked sheet row adds that sheet\'s entries with the stock '
          'records (equal to stock\'s for the same entries), then the other marked rows; duplicates -> -2 as stock; '
          'a real folder still gives dir_not_support (also mixed with sheet rows); sheet page: stock path; '
          'the real data set unchanged, nothing leaked')

    # locate the playing song; "no key edits" is F19 without its two locate words: no row matches the stock cue key
    nokey = bytearray(img)
    for va in (E_LOC1, E_LOC2):
        nokey[va - BASE:va - BASE + 4] = stock[va - BASE:va - BASE + 4]
    for name, image in (('F19', img), ('no key edits', bytes(nokey)), ('stock', stock)):
        w = ActionWorld(image, sheets)
        ds, data = w.open(D, **listing)
        names = [r[2] for r in w.rows(data)]
        k = w.locate_key(D + 'Elva.flac', 1, 1000)
        pos = w.c.call(SDS_GET_POS, ds, k['va'])
        pos = pos - (1 << 32) if pos & 0x80000000 else pos
        if name == 'F19':
            assert (k['name'], k['type'], k['cue']) == ('Elva.flac', 8, 0) and names[pos] == 'Elva.flac', (k, pos)
            k2 = w.locate_key(D + 'Gazel 02.flac', 1, 1000)
            p2 = w.c.call(SDS_GET_POS, ds, k2['va'])
            assert names[p2] == 'Gazel 02.flac'
            k3 = w.locate_key(D + 'Zebra.mp3', 0)
            assert names[w.c.call(SDS_GET_POS, ds, k3['va'])] == 'Zebra.mp3'
        elif name == 'no key edits':
            assert k['cue'] == 1 and k['name'] == D + 'Elva.flac' and pos == -1, (k, pos)
        else:
            assert k['cue'] == 1 and names[pos] == '02 Master of Motion', (k, pos)
            k3 = w.locate_key(D + 'Zebra.mp3', 0)
            assert names[w.c.call(SDS_GET_POS, ds, k3['va'])] == 'Zebra.mp3'
        print(f'{tag}locate {name}: key {k["name"]!r} type {k["type"]} cue {k["cue"]} start {k["start"]} -> row '
              f'{pos} {names[pos] if pos >= 0 else "(none: no scroll)"}')


# ---------------------------------------------------------------- checks

def text_instrs(elf):
    t = elf.get_section_by_name('.text')
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.skipdata = True
    return list(md.disasm(t.data(), t['sh_addr']))


def branch_targets(ins, lo_, hi_, exclude=None):
    out = []
    ex = exclude or (lo_, hi_)
    for x in ins:
        ops = [o.strip() for o in x.op_str.split(',')]
        if x.mnemonic.startswith(('b', 'j')) and ops and re.fullmatch(r'0x[0-9a-f]+', ops[-1]):
            t = int(ops[-1], 16)
            if lo_ <= t < hi_ and not (ex[0] <= x.address < ex[1]):
                out.append((hex(x.address), x.mnemonic, hex(t)))
    return out


def check_dead(img, ins, segs, lo_, hi_, starts):
    """Nothing outside [lo_, hi_) branches, calls (jal, bal) or addresses (lui/addiu) into it, and no word of the
    file holds the start of one of its functions (a callback pointer)."""
    bad = list(branch_targets(ins, lo_, hi_))
    last_lui = {}
    for x in ins:
        if lo_ <= x.address < hi_:
            continue
        ops = [o.strip() for o in x.op_str.split(',')]
        if x.mnemonic == 'lui':
            last_lui[ops[0]] = (int(ops[1], 0) << 16, x.address)
        elif x.mnemonic in ('addiu', 'ori') and len(ops) == 3 and ops[1] in last_lui:
            base, at = last_lui[ops[1]]
            v = int(ops[2], 0)
            addr = (base | v) if x.mnemonic == 'ori' else (base + v) & 0xffffffff
            if lo_ <= addr < hi_ and x.address - at < 64: bad.append((hex(x.address), 'address', hex(addr)))
    for a, b in segs:
        for k in range(a, b - 3, 4):
            v = int.from_bytes(img[k:k + 4], 'little')
            if v in starts and not (lo_ - BASE <= k < hi_ - BASE):
                bad.append(('pointer', hex(k), hex(v)))
    assert not bad, bad


def check_bss_unused(ins, lo_, hi_):
    """No lui/addiu or lui/load-store pair addresses the F19 .bss word."""
    bad, last_lui = [], {}
    for x in ins:
        ops = [o.strip() for o in x.op_str.split(',')]
        if x.mnemonic == 'lui':
            last_lui[ops[0]] = int(ops[1], 0) << 16
        elif len(ops) >= 2:
            m = re.fullmatch(r'(-?0x[0-9a-f]+|-?\d+)\((\$\w+)\)', ops[-1])
            if m and m.group(2) in last_lui:
                a = (last_lui[m.group(2)] + int(m.group(1), 0)) & 0xffffffff
                if lo_ - 0x200 <= a < hi_ + 0x200: bad.append((hex(x.address), x.mnemonic, hex(a)))
            elif x.mnemonic == 'addiu' and len(ops) == 3 and ops[1] in last_lui:
                a = (last_lui[ops[1]] + int(ops[2], 0)) & 0xffffffff
                if lo_ <= a < hi_: bad.append((hex(x.address), x.mnemonic, hex(a)))
    return bad


def mods_ranges(path):
    return [(int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2)))
            for m in re.finditer(r'\{0x([0-9a-f]+)u,\s*(\d+),', open(path).read())]


def main():
    player, out = sys.argv[1], sys.argv[2]
    out_bin = sys.argv[3] if len(sys.argv) > 3 else None
    stock = open(player, 'rb').read()
    assert hashlib.md5(stock).hexdigest() == STOCK_MD5
    elf = ELFFile(open(player, 'rb'))
    ins = text_instrs(elf)
    segs = [(p['p_offset'], p['p_offset'] + p['p_filesz']) for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD']
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN)
    dis = lambda b, a: [f'{x.mnemonic} {x.op_str}'.strip() for x in md.disasm(b, a)]
    D = lambda va, n: dis(stock[va - BASE:va + n - BASE], va)

    # stock expectations at the sites
    assert D(E_PARSE, 8) == ['jal 0x5498a4', 'nop']
    assert D(E_CUES - 4, 12) == ['lw $a0, 0x24($fp)', 'jal 0x5e7628', 'nop']
    assert D(E_DIR - 0x10, 0x20) == [
        'lw $v0, 0x78($fp)', 'lw $v0, 4($v0)', 'bnez $v0, 0x5e9328', 'nop',
        'lw $v0, 0x7c($fp)', 'lw $v1, 0xe8($v0)', 'lw $v0, 0x78($fp)', 'sw $v1, 4($v0)']
    assert D(E_CMP - 0x14, 0x1c) == [
        'lw $v0, 0x50($fp)', 'lw $v1, 0xe8($v0)', 'lw $v0, 0x60($fp)', 'move $a0, $v1', 'move $a1, $v0',
        'jal 0xac84a0', 'nop']
    # play list sites
    assert D(E_PCOPY - 8, 0x10) == ['move $a0, $v0', 'lw $a1, 0x48($fp)', 'jal 0xac7940', 'nop']      # strcpy
    assert D(E_RCOPY - 8, 0x10) == ['move $a0, $v0', 'lw $a1, 0x50($fp)', 'jal 0xac7940', 'nop']
    assert D(0x43a250, 8) == ['sw $v0, 0x38($fp)', 'lw $v0, 0x38($fp)'] and D(0x43a7ec, 4) == ['sw $v0, 0x34($fp)']
    assert D(E_PIMG - 4, 12) == ['lw $a0, 0x2c($fp)', 'lw $a1, 0x48($fp)', 'jal 0x436b70']             # insert_to_img_map
    assert D(E_RIMG - 4, 12) == ['lw $a0, 0x2c($fp)', 'lw $a1, 0x50($fp)', 'jal 0x436b70']
    for e, ra in ((E_PCUES, RA_PDF), (E_RCUES, RA_RPDF)):  # handle_cue(cue list, cue_to_list, rm_audio_file, 0, 0)
        assert D(e - 0x1c, 0x24) == ['sw $zero, 0x10($sp)', 'move $a0, $v0', 'lui $v0, 0x44', 'addiu $a1, $v0, -0x6474',
                                     'lui $v0, 0x44', 'addiu $a2, $v0, -0x63d8', 'move $a3, $zero', 'jal 0x53bdc0',
                                     'nop'], hex(e)
        assert e + 8 == ra
    # parse_dir_files / r_parse_dir_files frames: path, working copy, saved $ra and $fp
    assert D(PDF, 0x1c) == ['addiu $sp, $sp, -0x48', 'sw $ra, 0x44($sp)', 'sw $fp, 0x40($sp)', 'move $fp, $sp',
                            'sw $a0, 0x48($fp)', 'sw $a1, 0x4c($fp)', 'sw $a2, 0x50($fp)']
    assert D(RPDF, 0x20) == ['addiu $sp, $sp, -0x50', 'sw $ra, 0x4c($sp)', 'sw $fp, 0x48($sp)', 'sw $s0, 0x44($sp)',
                             'move $fp, $sp', 'sw $a0, 0x50($fp)', 'sw $a1, 0x54($fp)', 'sw $a2, 0x58($fp)']
    # add_file: frame (item at 0x240($fp)), the compares, the cue entry's directory copy
    assert D(ADD_FILE, 0x34)[-2:] == ['move $fp, $sp', 'sw $a0, 0x240($fp)'] and D(ADD_FILE, 4) == ['addiu $sp, $sp, -0x240']
    assert D(E_SAME1 - 0x1c, 0x24) == ['lui $v0, 0xaf', 'lw $v0, 0x1140($v0)', 'lw $v1, 0xc($v0)', 'lw $v0, 0x240($fp)',
                                       'lw $v0, 4($v0)', 'move $a0, $v1', 'move $a1, $v0', 'jal 0xac84a0', 'nop']
    assert D(E_SAME2 - 0x18, 0x20) == ['lui $v0, 0xaf', 'lw $v0, 0x1140($v0)', 'lw $v1, 0xc($v0)', 'lw $v0, 0xbc($fp)',
                                       'move $a0, $v1', 'move $a1, $v0', 'jal 0xac84a0', 'nop']
    assert D(E_CPAR - 0x10, 0x14)[-2:] == ['move $a2, $v0', 'jal 0xac6fe0']
    assert 'lw $a1, 0xa0($fp)' in D(E_CPAR - 0x10, 0x14)
    assert D(E_CPAR, 8) == ['jal 0xac6fe0', 'nop'] and D(0x44b9f8, 4) == ['lw $v0, 0xbc($fp)']
    for site, n in ((E_PARSE, 4), (E_CUES, 4), (E_DIR, 8), (E_CMP, 4), (E_PCOPY, 4), (E_PCUES, 4), (E_RCOPY, 4),
                    (E_RCUES, 4), (E_SAME1, 4), (E_CPAR, 4), (E_SAME2, 4)):
        assert not branch_targets(ins, site + 4, site + n + 4, exclude=(0, 0)), hex(site)
    for site in (E_PIMG, E_RIMG):          # one load replaced: a branch onto it would still be fine, but none exists
        assert not branch_targets(ins, site, site + 4, exclude=(0, 0)), hex(site)
    # mark mode and locate sites
    assert D(E_LIST, 8) == ['lui $v1, 0x5f', 'addiu $v1, $v1, -0x3178'] and D(E_LIST + 8, 4) == ['sw $v1, 0x18($v0)']
    assert D(E_LOVE, 8) == ['lui $v1, 0x5f', 'addiu $v1, $v1, -0x3ff0'] and D(E_LOVE + 8, 4) == ['sw $v1, 0x14($v0)']
    assert D(E_DIRMARK, 8) == ['lui $v1, 0x5f', 'addiu $v1, $v1, -0x4ac8'] and D(E_DIRMARK + 8, 4) == ['sw $v1, 0x12c($v0)']
    assert (0x5f << 16) - 0x3178 == SDS_ADD_LIST and (0x5f << 16) - 0x3ff0 == SDS_ADD_LOVE
    assert (0x5f << 16) - 0x4ac8 == SDS_IS_DIR_MARK
    assert D(E_LOC1 - 4, 12) == ['lw $v0, 0x4c($fp)', 'lw $v0, 4($v0)', 'sw $v0, 0x78($fp)']
    assert D(E_LOC2 - 4, 12) == ['lw $v0, 0x4c($fp)', 'lw $v0, 4($v0)', 'beqz $v0, 0x5e0eb8']
    for site, n in ((E_LIST, 8), (E_LOVE, 8), (E_DIRMARK, 8), (E_LOC1, 4), (E_LOC2, 4)):
        assert not branch_targets(ins, site, site + n, exclude=(0, 0)), hex(site)
    print('stock bytes at every site as expected; no branch into a changed word or a delay slot that changes')
    # sds_load_data frame: path at 0x2c($fp), data set at 0x48($fp)
    assert D(0x5e792c, 8) == ['sw $a0, 0x48($fp)', 'sw $a1, 0x4c($fp)']
    assert D(0x5e7944, 8) == ['lw $v0, 0x4c($fp)', 'sw $v0, 0x2c($fp)']
    print('frames checked: parse_dir_files (path 0x48, copy 0x38, $ra 0x44, $fp 0x40), r_parse_dir_files (path 0x50, '
          'copy 0x34), add_file (item 0x240, cue directory copy 0xbc)')

    fs = sorted((s['st_value'], s['st_size'], s.name) for s in elf.get_section_by_name('.symtab').iter_symbols()
                if s['st_info']['type'] == 'STT_FUNC' and GROUP[0] <= s['st_value'] < GROUP[1])
    check_dead(stock, ins, segs, *GROUP, {f[0] for f in fs})
    assert fs[0][0] == GROUP[0] and fs[-1][0] + fs[-1][1] == GROUP[1] and (CAVE_LO, 304, 'show_scroll_list_view_test') in fs
    print(f'dead group {GROUP[0]:#x}-{GROUP[1] - 1:#x} ({", ".join(f[2] for f in fs)}): no call, bal, branch, '
          'address or stored pointer into it from outside')
    fs3 = sorted((s['st_value'], s['st_size'], s.name) for s in elf.get_section_by_name('.symtab').iter_symbols()
                 if s['st_info']['type'] == 'STT_FUNC' and CAVE3[0] <= s['st_value'] < CAVE3[1])
    check_dead(stock, ins, segs, *CAVE3, {f[0] for f in fs3})
    assert fs3[0][0] == CAVE3[0] and fs3[-1][0] + fs3[-1][1] == CAVE3[1] and \
        [f[2] for f in fs3] == ['SetRect', 'show_side_back_test', 'draw_content', 'view_destroy'], fs3
    assert not [x for x in ins if x.mnemonic in ('bal', 'bgezal', 'bltzal') and CAVE3[0] <= int(x.op_str.split(',')[-1], 16)
                < CAVE3[1]]                # (also covered by check_dead's branch targets)
    print(f'dead group {CAVE3[0]:#x}-{CAVE3[1] - 1:#x} ({", ".join(f[2] for f in fs3)}): no call, bal, branch, '
          'address or stored pointer into it from outside (cave 3)')
    bad = check_bss_unused(ins, *BSS_USED)
    assert not bad, bad
    bss_end = max(p['p_vaddr'] + p['p_memsz'] for p in elf.iter_segments() if p['p_type'] == 'PT_LOAD')
    assert bss_end <= BSS_USED[0] and BSS_USED[1] <= (bss_end + 0xfff) & ~0xfff
    print(f'.bss word {BSS_USED[0]:#x}: beyond the last segment end {bss_end:#x}, in its zero-filled page, unreferenced')

    cave, labels = gen_cave()
    assert CAVE_LO + len(cave) == CAVE1_END, hex(CAVE_LO + len(cave))
    assert {k: labels[k] for k in CAVE1_FUNCS} == CAVE1_FUNCS, 'a function of cave 1 moved'
    cave2, lab2 = gen_cave2(labels)
    assert CAVE2_LO + len(cave2) <= CAVE2_END, hex(CAVE2_LO + len(cave2))
    labels.update(lab2)
    cave3, lab3 = gen_cave3(labels)
    assert CAVE3[0] + len(cave3) <= CAVE3[1], hex(CAVE3[0] + len(cave3))
    labels.update(lab3)

    edits, new = [], bytearray(stock)
    def add(va, b, note):
        off = va - BASE
        edits.append({'va': hex(va), 'file_offset': hex(off), 'orig': stock[off:off + len(b)].hex(), 'new': b.hex(),
                      'note': note})
        new[off:off + len(b)] = b
    J = lambda t: le(3 << 26 | (t >> 2) & 0x03ffffff)
    LW = lambda rt, off, rs: le(0x23 << 26 | R[rs] << 21 | R[rt] << 16 | off)
    add(E_PARSE, J(labels['f19_parse']), 'sds_load_data: jal parse_dir_by_path -> jal f19_parse '
        '(a sheet path "<dir>/<name>.cue/" lists <dir>/)')
    add(E_CUES, J(labels['f19_cues']), 'sds_load_data: jal handle_file_cue -> jal f19_cues (directory: one folder row per '
        'valid sheet, every plain file listed, entries freed; sheet path: only that sheet\'s entries)')
    add(E_DIR, J(labels['f19_entry_dir']) + LW('a0', 0x7c, 'fp'),
        'do_click, cue entry: `lw v0,0x7c(fp); lw v1,0xe8(v0)` -> `jal f19_entry_dir; lw a0,0x7c(fp)` '
        '(add_file gets data+0xe8, the sheet path)')
    add(E_CMP, J(labels['f19_dircmp']), 'sds_update_playing_data: jal strcmp -> jal f19_dircmp '
        '(the playing entry is marked in a sheet view)')
    add(CAVE_LO, cave, 'F19 code in the dead show_scroll_list_view_test group: cuepath, f19_parse, f19_cues, f19_ins, '
        'f19_stop, purge, insert_row, f19_entry_dir, f19_norm, f19_dircmp')
    add(CAVE2_LO, cave2, 'F19 play list code (same dead group): f19_pcopy, f19_pcues, f19_samelist, f19_cueparent')
    add(E_PCOPY, J(labels['f19_pcopy']), 'parse_dir_files: jal strcpy -> jal f19_pcopy (the working copy of a sheet path '
        'is cut to "<dir>/")')
    add(E_PIMG, LW('a1', 0x38, 'fp'), 'parse_dir_files: insert_to_img_map(dirent, path) -> (dirent, working copy)')
    add(E_PCUES, J(labels['f19_pcues']), 'parse_dir_files: jal handle_cue -> jal f19_pcues (sheet: its entries only; '
        'directory: plain files only)')
    add(E_RCOPY, J(labels['f19_pcopy']), 'r_parse_dir_files: jal strcpy -> jal f19_pcopy')
    add(E_RIMG, LW('a1', 0x34, 'fp'), 'r_parse_dir_files: insert_to_img_map(dirent, path) -> (dirent, working copy)')
    add(E_RCUES, J(labels['f19_pcues']), 'r_parse_dir_files: jal handle_cue -> jal f19_pcues')
    add(E_SAME1, J(labels['f19_samelist']), 'add_file, file: jal strcmp -> jal f19_samelist (same directory and a list '
        'of plain files)')
    add(E_CPAR, J(labels['f19_cueparent']), 'add_file, cue entry: jal strncpy -> jal f19_cueparent (a sheet path in '
        'node+4 replaces the audio file\'s directory)')
    add(E_SAME2, J(labels['f19_samelist']), 'add_file, cue entry: jal strcmp -> jal f19_samelist (the same sheet, or '
        'the same directory and its stock list)')
    LUI_ADDIU = lambda t: le(0xf << 26 | R['v1'] << 16 | hi(t)) + le(9 << 26 | R['v1'] << 21 | R['v1'] << 16 | lo(t))
    add(CAVE3[0], cave3, 'F19 mark mode code (dead show_side_back_test group): f19_issheet, f19_isdirmark, f19_add_love, '
        'f19_add_list, f19_add, f19_collect')
    add(E_LIST, LUI_ADDIU(labels['f19_add_list']), 'create_storage_song_data_set: ds+0x18 sds_do_add_list -> '
        'f19_add_list (a marked sheet row adds its entries to the play list)')
    add(E_LOVE, LUI_ADDIU(labels['f19_add_love']), 'create_storage_song_data_set: ds+0x14 sds_do_add_love -> '
        'f19_add_love (a marked sheet row adds its entries to the favourites)')
    add(E_DIRMARK, LUI_ADDIU(labels['f19_isdirmark']), 'create_storage_song_data_set: data+0x12c sds_get_is_dir_mark -> '
        'f19_isdirmark (a marked sheet row is no folder for dir_not_support)')
    MOVE_V0_0 = le(0x00001021)
    add(E_LOC1, MOVE_V0_0, 'file_browser_update_display_path: key cue flag `lw v0,4(v0)` -> `move v0,zero` (locate a '
        'playing entry by its audio file\'s name)')
    add(E_LOC2, MOVE_V0_0, 'file_browser_update_display_path: `lw v0,4(v0)` -> `move v0,zero` (take the file name '
        'branch: the audio file row, which F19 lists)')
    for e in edits:                        # every changed word lies in the stock image as checked above
        assert bytes.fromhex(e['orig']) == stock[int(e['file_offset'], 16):int(e['file_offset'], 16) + len(e['new']) // 2]

    emulate_all(stock, bytes(new), labels)
    emulate_mark_locate(stock, bytes(new), labels)

    # overlaps with every other spec, src/mods.c and B11
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(out))))   # research/
    others = []
    for p in sorted(glob.glob(os.path.join(root, 'work', '*', 'patch.json'))):
        if os.path.abspath(p) == os.path.abspath(out):
            continue
        for e in json.load(open(p)).get('edits', []):
            o = int(e['file_offset'], 16); others.append((o, o + len(e['new']) // 2, os.path.relpath(p, root)))
    nspec = len({x[2] for x in others})
    mods = os.path.join(os.path.dirname(root), 'src', 'mods.c')
    mr = mods_ranges(mods)
    others += [(a, b, 'src/mods.c') for a, b in mr]
    others += [(0x6ce538, 0x6ce538 + 504, 'B11 table'), (0x13a21c, 0x13a220, 'B11 code')]
    own = {(int(e['file_offset'], 16), int(e['file_offset'], 16) + len(e['new']) // 2) for e in edits}
    others = [x for x in others if (x[0], x[1]) not in own]   # this mod's own rows (its patch.json, src/mods.c)
    clash = [(e['va'], hex(c), hex(d), p) for e in edits for c, d, p in others
             if int(e['file_offset'], 16) < d and c < int(e['file_offset'], 16) + len(e['new']) // 2]
    assert not clash, clash
    # the caves' whole ranges are untouched by everyone else
    assert not [x for x in others if x[0] < CAVE2_END - BASE and CAVE_LO - BASE < x[1]]
    assert not [x for x in others if x[0] < CAVE3[1] - BASE and CAVE3[0] - BASE < x[1]]
    print(f'no overlap with {len(others)} ranges ({nspec} other patch.json files, {len(mr)} src/mods.c ranges, B11)')

    md5_new = hashlib.md5(new).hexdigest()
    print()
    names = {v: k for k, v in labels.items() if not re.match(r'(cp|fp|fc|pg|ir|ed|dc|st|pk|pc|sl|cq|is|dm|ad)_', k)}
    for e in edits:
        va = int(e['va'], 16)
        print(f'== {e["va"]} ({e["note"]})')
        before, after = dis(bytes.fromhex(e['orig']), va), dis(bytes.fromhex(e['new']), va)
        if va in (CAVE_LO, CAVE2_LO, CAVE3[0]):
            before = before[:4] + ['...']
        for k in range(max(len(before), len(after))):
            a_ = va + 4 * k
            tag = f'{names[a_]}:' if a_ in names else ''
            print(f'  {a_:x}: {before[k] if k < len(before) else "":28} -> {tag:16}{after[k] if k < len(after) else ""}')
    json.dump({'target': 'usr/project/bin/player', 'id': 'F19',
               'description': 'Cue sheets as folders in the file browser: a directory lists its folders, '
                              'M3U files, one folder row per valid cue sheet and every plain file; its play list is the '
                              'plain files only; tapping a sheet row lists its entries, and tapping an entry plays that '
                              'sheet\'s entries only, in sheet order; back returns to the row; in mark mode a marked sheet '
                              'row adds its entries to the favourites or a play list; locating a playing entry scrolls '
                              'to its audio file',
               'cave': f'{CAVE_LO:#x}-{CAVE_LO + len(cave) - 1:#x} and '
                       f'{CAVE2_LO:#x}-{CAVE2_LO + len(cave2) - 1:#x}, {len(cave) + len(cave2)} bytes of the '
                       f'dead show_scroll_list_view_test group {GROUP[0]:#x}-{GROUP[1] - 1:#x}; '
                       f'{CAVE3[0]:#x}-{CAVE3[0] + len(cave3) - 1:#x} ({len(cave3)} bytes) in the dead '
                       f'show_side_back_test group {CAVE3[0]:#x}-{CAVE3[1] - 1:#x}',
               'bss': f'{BSS_USED[0]:#x}-{BSS_USED[1] - 1:#x} (+0 kind of the last parsed play list: 0 plain files, '
                      f'1 stock entries and files, 2 one sheet; +4..+0x17 data, previous '
                      f'sheet, next sheet, entry count, count at the previous sheet for f19_cues/f19_ins/f19_stop)',
               'functions': {k: hex(v) for k, v in labels.items() if v in names},
               'stock_md5': STOCK_MD5, 'patched_md5': md5_new, 'edits': edits}, open(out, 'w'), indent=2)
    print('\nwrote', out, '; stock + F19 md5', md5_new)
    if out_bin:
        open(out_bin, 'wb').write(new)
        print('wrote', out_bin)


if __name__ == '__main__':
    main()
