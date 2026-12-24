# Marquee (ping-pong) survey, player FW1.1.1

All addresses are virtual addresses in `firmware/rootfs/out/usr/project/bin/player` (file offset = vaddr − 0x400000).
Disassembly dumps used for these notes are in this folder (`*.s`).

## 1. Why nothing moves today

### Now Playing title (scroll_text_view)

`create_play_title_view` 0x592bd0 calls `create_scroll_text_view_ex(rect, text, 0x1c, color, s1, v1, 0)` at 0x592d4c.

The 7th argument (stack 0x18) is the scroll mode, and it is 0 (0x592d38 `sw zero,0x18(sp)`).

`create_scroll_text_view_ex` 0x696a70 only sets `priv+0x1c = 1`, calls `init_st_scroll_timer` and sets flag 0x40 when that argument is non-zero (0x696bd0).

So the title's `priv+0x1c` is 0 and no timer exists (`priv+0x20` = 0).

`st_start_scroll` 0x6989e8 and `st_stop_scroll` 0x698ab4 return at once unless `priv+0x1c == 1`.

`disp_update_play_title` 0x592ff0 (`st_start_scroll` + `set_st_view_text`) and `set_st_view_text` 0x696f48 (calls `st_stop_scroll`/`st_start_scroll` only if `priv+0x1c != 0`) therefore do nothing about scrolling.

`set_st_on_timer_mode` 0x698b30 (sets mode 1, inits the timer) has no callers and no pointer references.

The other two creators, `create_container_view_whit_st` (0x625004) and `show_ebook_reading_win` (0x6f8cf8), also pass mode 0: no scroll_text_view in the player ever scrolls.

Dead helpers with no `jal`, no address reference and no stored pointer (checked with `xrefs.py` and `ptr.py`): `is_title_text_need_scroll` 0x593378, `title_text_scroll` 0x5933c4, `title_text_stop_scroll` 0x593410, `ptv_update_scroll_status` 0x593af4, `update_1st_scroll_status` 0x594df8, `update_2sec_scroll_status` 0x596b98, `set_st_on_timer_mode`, `start_scroll_text` 0x52bc80, `cancel_scroll_text` 0x52bca8, `delay_scroll` 0x52bcd0, `lang_eng_item_need_scroll` 0x56a6b4, `lang_eng_item_scroll` 0x56a79c, `text_view_attach_scroll_ts` 0x69a594, `text_view_detach_scroll_ts` 0x69a5d4.

`title_text_scroll` even calls the text_view scroll functions on the title, which is a scroll_text_view (wrong type), so the stock leftovers are not just disabled but broken.

`ptv_scroll_status` (0xaf2300) is only read by `get_title_view_invalid_rects` 0x593868 (adds a child's rect if child+0x8c or the status is set); it stays 0.

The stock scroll_text timer, if it were enabled: `create_timer_service(1000 ms, 0, view, st_timer_callback)`, `set_exec_count(0x7fffffff)`; `st_timer_callback` 0x69847c steps `priv+0x74` by −20 px every second down to `−priv+0x70`, then jumps back to 0, then `invalid_vg(view,4)` and `refresh_screen()`.
That is a jerky one-way marquee, not a ping-pong.

### Now Playing artist and other text_views

`text_view` scroll support (`text_view_start_scroll` 0x698ebc: `create_timer_service(600 ms, 0, view, scroll_callback 0x699670)`, step −12 px with wrap and a 60 px gap) is only called from the dead `title_text_scroll`.
`text_view_need_scroll` 0x698e84 only from the dead `is_title_text_need_scroll`, `text_view_stop_scroll` 0x699020 only from the dead `title_text_stop_scroll`.

Even if started, `scroll_callback` only sets `priv+0x48 |= 0x40` and `refresh_screen()`; it never calls `invalid_vg`, so the window skips drawing, and `text_view_draw` zeroes `priv+0x48` (0x699c2c) before it tests bit 0x40 (0x699c64), so the bit never forces a blit.

### Lists

The file browser rows (`file_item_draw` 0x69e044) contain a finished but unused "scroll" repaint path (flag 0x80, offset `priv+0x94`, overflow `priv+0x90`); nothing in the player ever sets the flag or the offset (only `set_slv_file_item_title` zeroes them).

Other list types (`sl_item.c` song lists, `file_list_item.c`, category, play list, like, settings, theme lists) have a stock "selected row" marquee: `*_item_need_scroll` / `*_item_scroll` start `create_timer(cb, 0x258, view, end_cb)`; the callback adds 2 px modulo (text width + gap), sets view+0x8c and `refresh_screen()` without `invalid_vg`.
It runs only for the row passed to the select listener (`on_item_select`, `on_win_resume`, `*_fast_scroll_end`), at 2 px per tick, and without `invalid_vg` it most likely never reaches the screen either (see §4).

The Song info list (`show_new_play_info_win`) has no scroll code at all.

### What a redraw needs (from `win_msg_handler` 0x470778, message 0xb1)

`refresh_screen` 0x424760 posts message 0xb1 to the app window (`PostMessage`, PLT 0xac8040); `main_msg_handler` 0x421adc drops it while the screen is off, else `dist_message` → `win_msg_handler(win, 0xb1, …)`.

`win_msg_handler`: `root = *(win+0)`; `root->is_invalid` (+0x4c, default `def_is_view_group_invalid` 0x6103bc: any view in the tree with +0x8c set); if false, nothing is drawn.
Then `root+0x98` bit 2 → measure (+0x70), bit 1 → layout (+0x3c), bit 4 → `root->group_draw` (+0x2c, `def_draw` 0x610884).

`invalid_vg(view, flags)` 0x60f9c8 sets `view+0x8c = 1`, `view+0x98 |= flags` and recurses into the parent `view+0xb8`.

So a moving view needs `invalid_vg(view, 4)` + `refresh_screen()` (what `st_timer_callback` does); setting +0x8c alone (the list-item timers) is not enough.

## 2. Now Playing screen (new_playing_win.c, `show_playing_win_action` 0x58a4fc)

Children of the window: `create_play_title_view` (title bar), `create_playing_control_view`, `create_lrc_cover_view` 0x587600 (cover page; contains `create_play_code_info` 0x58a9f0 with two text_views, fonts 0x12/0x13, codec and quality), `create_playing_lrc_view_ex`, `create_ab_repeat_view`, all put into `create_playing_view` 0x59f730 (cached 340 × 800 mem DC for page swipes).

Title bar `create_play_title_view` 0x592bd0 (parent measured 330 × 60, `on_title_view_measure` 0x593960; children laid out by `title_view_on_layout` 0x59345c, each centred horizontally on the parent):

- id 1, title: scroll_text_view, font 0x1c (28 px), white, rect 0,0–340,45 (SetRect at 0x592cd0), `set_scroll_text_pos(view,1)` (priv+0x18 = 1 = DT_CENTER), top margin +0xec = 5; text set by `disp_update_play_title` 0x592ff0 (from `update_playing_song_info` 0x5a0b1c; song title, or file name after the last '/').
- id 2, artist: text_view, font 0x12 (18 px), top 0x2d; text set by `disp_update_play_artist` 0x593050 → `text_view_set_text` (artist or `unknow_aritist`); width = min(text width, available) from `text_on_measure` 0x69a184, so it is centred when it fits and cut at the right edge when not.
- ids 3/4: index and "/count" text_views, font 0xc.

The album is not shown anywhere on the Now Playing screen (title bar = title + artist; cover page = cover + codec info).
The album appears in the Song info list (row 2) and in category lists; the lock screen (`song_info_on_draw` 0x6711dc) draws title and artist directly with two `DrawText` calls (not covered below).

Drawing of the scroll_text_view (`scroll_text_on_draw` 0x697524, priv = view+0x80, 0x78 bytes):

- priv: +0 font, +4/+8/+0xc colours, +0x10 text (`string_cp`, malloc'd), +0x14 dirty flags (0x02 background, 0x08 new mem DC, 0x10 render text, 0x20 measure, 0x40 start scroll), +0x18 align (DT_*), +0x1c scroll mode, +0x20 timer, +0x24 "keep offset" (set by `st_on_pause` 0x698420 from `close_play_title_res`; `set_st_view_text` zeroes the offset only if it is 0, then clears it), +0x28..+0x34 box (l,t,r,b), +0x38..+0x44 text rect, +0x48..+0x54 view rect copy, +0x5c..+0x68 margins, +0x6c text width (`get_string_max_width` 0x6972c0), +0x70 overflow = text right − box right (> 0 when it does not fit), +0x74 x offset (≤ 0).
- The whole line is rendered once into a mem DC (view+0x88, width = text right) with `DrawText` format 0x20 (DT_SINGLELINE, left) if overflow > 0, else `priv+0x18 | 0x20` (centred); every draw then `BitBlt`s the box from source x = `priv+0x38 − priv+0x74`.
- With view+0x8c set and no flag bits, the draw is just that BitBlt (0x697b08): cheap, and the offset is honoured.

Drawing of text_view (`text_view_draw` 0x699790, priv = view+0xb0, 0x68 bytes):

- priv: +4 scroll timer, +8 font, +0xc/+0x10/+0x14/+0x1c colours, +0x18 align (setter dead), +0x20 text, +0x28/+0x2c text size (mem DC size), +0x30 "needs scroll" (1 when text wider than the view, set by `alloc_mem_dc` 0x699208; 0 from `text_view_set_text`; read only by dead code), +0x34 x offset (≤ 0), +0x38..+0x44 absolute draw rect, +0x48 dirty flags, +0x50 fixed size, +0x5c fixed h-centre (DT 0x25 instead of 0x24), +0x60 colour key, +0x64 attached timer.
- Text is rendered into the mem DC (DT 0x24 = single line + vcentre, left) when flags say so; the blit uses source x = −`priv+0x34`, width = view width; a second blit for wrap-around only happens when −offset > text width − view width + 60, so offsets in [−overflow, 0] are safe.
- The blit only happens if something was rendered, the window framebuffer is dirty, or **view+0x90 != 0** (cleared at 0x699c7c).

## 3. Song info list and file browser rows

### Song info (`show_new_play_info_win` 0x5884a4, window id 0xe)

Opened from the Now Playing menu (`item_on_click`+0xe0, 0x591edc) and the control-view button (`btn_on_clicked`+0xac, 0x596e64).

A `create_scroll_list_view` (340 × 767 at y 0x21) with 8 rows (`get_song_info_item_view` 0x588668: `create_click_able_view`, own 340 × h mem DC at view+0x88, font 0x18); row index in view+0x84.

Row draw `item_view_draw` 0x588864 (jump table at 0xa160ac): row 0 title (or file name), 1 artist, 2 album, 3 genre (`unknow_*` fallbacks), 4 sample rate, 5 bits, 6 duration, 7 size.
Only when view+0x8c is set: FillBox the row, `FillBoxWithBitmap` the icon at x 13, `SetRect(&rc, 0x3a, 0, w, h)` (0x588e74), `SelectFont` (0x588e94), text colour white (0x588ed0), `DrawText(hdc, text, -1, &rc, 0x24)` (0x588f04); then separator lines and the `BitBlt` of the row.
Long text is simply cut at the row's right edge (no ellipsis, no scroll).

### File browser (`show_file_browser_win_ex` → `create_file_scroll_list_view_ex` 0x69bab0)

Rows: `create_slv_file_item` 0x69dc90 (from `get_file_child_view`), draw `file_item_draw` 0x69e044, priv = view+0x80 (0x98 bytes, calloc), own mem DC at view+0x88.

priv: +0 title (pointer into the data-set node; `set_slv_file_item_title` 0x69df0c from `bind_file_child_data`), +4 artist, +0x10/+0x14 fonts, +0x28 dirty flags (0x01 icon, 0x02 title, 0x08 action icon, 0x10 background, 0x20 artist, **0x80 title re-scroll**), +0x2c..+0x38 title rect (l,t,r,b), +0x8c "playing" (theme colour), **+0x90 overflow** = left + text width − max right (set at the title draw, 0x69eb24), **+0x94 x offset** (≤ 0).

Title draw (flag 0x02): left 0x0e/0x06/0x4a depending on mark mode and icon, max right = row width − 0x1f − action icon / − 0x5a / − 0x0c; right = min(max right, left + text width); `DrawText` format 0x20; cut at the right, no ellipsis.

Flag 0x80 path (0x69ed2c–0x69ef00): `SelectClipRect(title rect)`, FillBox the title rect with rgba(25,25,25), `DrawText` at left + `priv+0x94`, `SelectClipRect(full row)`; then the row is blitted.
This is a complete, unused per-row scroll repaint.

Rows are children of the list view (head view+0x18, next +0x20, parent +0xb8 = list, set at 0x692f20) and are recycled on scroll (rebind resets +0x90/+0x94).

## 4. Primitives and timers

PLT (MiniGUI; `dis.py` mislabels them):

| PLT | Function | Seen as |
| --- | --- | --- |
| 0xac7030 | `DrawTextEx2(hdc, text, -1, RECT*, indent=0 (sp+0x10), format (sp+0x14), 0 (sp+0x18))` | `snd_pcm_mmap_writei+0x30` |
| 0xac7bd0 | `BitBlt(src, sx, sy, w, h, dst, dx, dy, 0)` | `close+0x40` |
| 0xac7de0 | `FillBox(hdc, x, y, w, h)` | `malloc+0x170` |
| 0xac7df0 | `FillBoxWithBitmap(hdc, x, y, w, h, bmp)` | `malloc+0x180` |
| 0xac8340 | `SelectFont(hdc, font)` | `munmap+0x120` |
| 0xac6c00 | `SetDCAttr(hdc, attr, value)` (0 bk colour, 2 brush, 3 text colour, 4 bk mode as used) | `PLT+0xa0` |
| 0xac7010 | `GetFontHeight(hdc)` | `snd_pcm_mmap_writei+0x10` |
| 0xac7db0 | `SelectClipRect(hdc, RECT*)` | `malloc+0x140` |
| 0xac7f30 / 0xac8400 | `GetClipBox` / `ClipRectIntersect` | |
| 0xac8040 | `PostMessage` | |

Player helpers: `get_draw_text_size` 0x53a524 (hdc, text, RECT* out; < 0 on error), `get_draw_text_width` 0x541714 (hdc, text), `cal_draw_text_size` 0x53a744, `get_string_max_width` 0x6972c0, `create_mem_dc` 0x42fbc4 (w, h), `delete_mem_dc` 0x42fd38, `create_font` 0x53d78c (size), `get_color` 0x42fd80, `get_color_rgba` 0x42fddc, `invalid_vg` 0x60f9c8, `refresh_screen` 0x424760 (async), `refresh_screen_sync` 0x4247bc, `get_screen_status` 0x424e30, `get_cur_window` 0x471e10, `lg_os_ticks_64bit` 0x53d838.

Timer service (timer_service.c):

- `create_timer_service(interval_ms as int64 in a0/a1, arg a2, cb a3)` 0x46b310: calloc 0xa8; +0 interval, +0x88 cb, +0x8c done cb, +0x90 exit, +0x94 arg, +0x98 exec count (default 1), +0x9c executed, +0xa0 message queue; starts its own pthread (`loop` 0x46c35c, stack 1 MB).
- `set_exec_count(ts, n)` 0x46d010: +0x98 = n (0x7fffffff = forever, the loop never ends).
- `start_new_job(ts)` 0x46c0e4: message 2 (start); `start_new_job_immediately` 0x46d124: message 3 (first call at once); `start_new_job_wrap` 0x46cb64 variant.
- `loop`: wait for a job, then per iteration `wait_time_pass` 0x46c8f0 (`pthread_cond_timedwait` for interval ms); on timeout and if not cancelled, `cb(arg)` under mutex ts+0x40; repeat exec-count times.
- `cancel_timing(ts)` 0x46b734: message 1 (stop; the thread waits for the next start).
- `destroy_timer(ts)` 0x46b9ac: exit flag, signal, `pthread_join`, free; the stock views destroy their own timers this way (`scroll_text_destroy`, `text_view_destroy`), so a callback never outlives its view.
- **Callbacks run on the timer's own thread**, not the GUI thread; the stock callbacks only change fields and post 0xb1.
- `create_timer` 0x46ab24 (cb, interval, arg, end cb) / `cancel_timer` 0x46ae90: the other (worker) timer used by the list-row marquees.

## 5. Proposed design

One walker in the GUI thread, one tick timer, no per-view timers, no stored pointers that are ever dereferenced.

### Hook A: walker in `win_msg_handler`, message 0xb1 (2 words)

```
4707b4: lw  v0,0x30(fp)   ->  jal mq_walk
4707b8: lw  v0,0(v0)      ->  lw  a0,0x30(fp)     ; delay slot, a0 = win
4707bc: beqz v0,exit         (unchanged; mq_walk returns v0 = *(win))
```

`mq_walk(win)` runs before the invalid test, measure, layout and draw of every refresh of every window, in the GUI thread:

1. `d = g_tick − g_seen; g_seen = g_tick; d = min(d, 4)` (ticks since the last walk; extra 0xb1s from other sources give d = 0, so speed does not depend on them).
2. Iterative walk of the live tree from `root = *(win)`: first child +0x18, next +0x20, parent +0xb8, skipping views with +0x9c == 0.
3. Dispatch on the draw function view+0x30:
   - 0x697524 (scroll_text): O = priv+0x70; counter c = priv+0x24 (0 after `set_st_view_text` → restart; we keep it ≥ 1; `st_on_pause` sets 1 → restart on return); offset field priv+0x74; repaint = `invalid_vg(v,4)`.
   - 0x699790 (text_view): active if priv+0x30 ≥ 1 (1 = freshly laid out by `alloc_mem_dc`, so c = priv+0x30 doubles as counter and restart marker); O = priv+0x28 − (priv+0x40 − priv+0x38); offset field priv+0x34; repaint = view+0x90 = 1 and `invalid_vg(v,4)`.
   - 0x69e044 (file browser row): O = priv+0x90; offset priv+0x94; counter in a small table keyed by (view, title pointer priv+0) so a rebound row restarts; repaint = priv+0x28 |= 0x80 and `invalid_vg(v,4)`.
   - 0x588864 (Song info row, rows 0–3): O and counter in the table (O stored by Hook B); repaint = `invalid_vg(v,4)` (full row redraw).
4. `c += d`; `off = pingpong(c, O)`; write only if changed, then repaint; count active views.
5. Table sweep (entries not seen in this walk are freed; their pointers are only ever compared).
6. Timer control: if active views and the timer is stopped → create once (`create_timer_service(40,0,0,mq_tick)`, `set_exec_count(ts,0x7fffffff)`) and `start_new_job`; if none and it runs → `cancel_timing`.
7. Return `v0 = *(win)`.

`mq_tick(arg)` (timer thread): `g_tick++`; if `get_screen_status()` → `refresh_screen()`; else `cancel_timing(g_ts)` and clear the running flag (the screen-on refresh restarts it through the walker).

`pingpong(c, O)` with step s px per tick, n = ceil(O/s), pause P ticks, period T = 2P + 2n, c kept in [1, T] by subtracting T:
c < P → 0; c < P+n → −(c−P)·s; c < 2P+n → −O; else → −(O − (c−2P−n)·s), clamped to [−O, 0].
Suggested 40 ms tick, s = 1 px (25 px/s) or s = 2 at 50 ms; P ≈ 2.5 s (60 ticks at 40 ms).

### Hook B: Song info row text (1 word)

0x588f04 `jal DrawText` → `jal mq_pi_text` with the same register and stack arguments.
`mq_pi_text` reads the row view from the caller's frame (`lw 0x84($fp)`), and for rows 0–3: width = `get_draw_text_width(hdc, text)` (font already selected at 0x588e94), O = width − (rc.right − rc.left); stores O in the table (key = text pointer); then `SelectClipRect(hdc, rc)`, `DrawText` with rc.left + offset, `SelectClipRect(hdc, {0,0,w,h})`.
Rows 4–7 and fitting rows: plain `DrawText` as stock.

### Size and caves

About 270 instructions (≈ 1.1 KB): walker + DFS ~70, four adapters ~70, table ~35, pingpong ~25, timer control and tick ~35, Hook B ~45.
Data: 16 table entries × 16 bytes + ~16 bytes of globals ≈ 0.3 KB in the free `.bss` tail 0xb29a68–0xb29dff.

Code caves:

- Free per HANDOFF: the rest of `delete_all_song_list` 0x493e68–0x49439f (1336 B, fits everything), the rest of `print_m3u_list` 0x522710–0x5228b7 (424 B), the rest of `gapless_thread` 0x4b0008–0x4b00d3 (204 B).
- New dead block next to the views, not used by any mod (checked against HANDOFF, `src/` and xrefs/ptr): `text_view_need_scroll` + `text_view_start_scroll` + `text_view_stop_scroll` 0x698e84–0x69909f (540 B, only callers are the dead title_text_* functions) and `scroll_callback` + `scroll_done_callback` 0x699670–0x69978f (288 B, referenced only from `text_view_start_scroll`); also the dead title helpers 0x593378–0x59345b (228 B).
- `st_timer_callback` + `init_st_scroll_timer` 0x69847c–0x6989e7 (1388 B) are never executed (all creators pass mode 0) but are still `jal` targets behind guards; avoid.

### Risks

- CPU: while something overflows, a refresh every 40 ms; each runs the invalid test and the draw walk of the window (most views early-out) and blits only the moving views (title box 340 × 45, a text_view, a row). List flinging already refreshes at about 33 fps. Possible slower tick (50 ms) if needed.
- Power: the tick thread stops itself while the screen is off (0xb1 is dropped then anyway) and when no view overflows.
- Destroyed views: none can be touched; the walker only sees the live tree in the GUI thread; the timer touches only globals; the timer service is never destroyed.
- Multiple views: each has its own counter; they start together after a refresh of the window and run at the same pace.
- Scope: every overflowing text_view and scroll_text_view in every window would move (menus, settings, picture viewer and ebook titles); if that is too much, restrict by window or view id.
- `text_view_draw` reads the offset as −priv+0x34 and has a wrap blit beyond overflow + 60 px: never reached with offsets in [−O, 0].
- File browser rows: the stock 0x80 path fills with rgba(25,25,25); fine for normal rows; check a pressed/marked row on the device. The artist line of two-line rows is not covered.
- Not covered: the lock screen (direct `DrawText`), the other list types (they have their own row items and draw functions; the same adapter pattern applies), the old `play_win.c` (adaptive text views).
- To verify on the device: that view+0x90 = 1 plus `invalid_vg(v,4)` makes the artist text_view blit (from the code it does), and the row colours of the 0x80 path.
