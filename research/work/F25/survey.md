# Date and time formats on the M3 Pro display — survey

Player FW1.1.1 (`firmware/rootfs/out/usr/project/bin/player`), read-only survey, 2026-12-23.
Screen 340 x 400 visible (framebuffer 340 x 800), font `msyh.ttf` (MiniGUI `create_font(size)`), glibc 2.16, no locale and no time zone on the device.

## PLT names (dis.py mislabels these)

| PLT stub | Name |
| --- | --- |
| 0xac6c30 | sprintf |
| 0xac8300 | snprintf |
| 0xac8290 | strftime |
| 0xac8150 | gmtime |
| 0xac6f20 | localtime |
| 0xac7c00 | time |
| 0xac7030 | DrawTextEx2 |
| 0xac8340 | SelectFont |
| 0xac8260 | FillBitmapPartInBox |
| 0xac7df0 | FillBoxWithBitmap |
| 0xac6c00 | SetDCAttr |
| 0xac7800 | strlen |
| 0xac7940 | strcpy |
| 0xac7f20 | strcat |

Full map: `plt.txt` next to this file (made by `plt.py`).

## Time source

`get_cur_date` 0x531c04: `time(NULL)` then `gmtime` (0xac8150, static `struct tm`, shared with `localtime`), returns the `struct tm *`.
Field offsets: sec 0, min 4, hour 8, mday 0xc, mon 0x10, year 0x14, wday 0x18.
The log boilerplate also calls `get_cur_date`, so the xref list of it (≈1000 functions) is mostly logging.
`set_time_of_day` 0x531b80 also uses `gmtime`; the pedometer history uses `localtime` (same result, no TZ).

## 1. Every place a time or date is drawn

All are text drawn with `DrawTextEx2`/text views in `msyh`; no digit bitmaps.
The clock faces 2–4 use bitmaps for the dial background and hands (`get_tls_dial2/3/4`, `_center`, `_min`, `lineSDFAABB`), but their date line is text.

### 1a. Status bar clock (all screens)

- Text view id 7 inside the linear layout id 0x2bc of the toolbar (`toolbar` global 0xaf23c0, layout at `toolbar+0x98`).
- Created in `init_toolbar` at 0x5fdef4–0x5fdf90: `toolbar_format_time(fp+0xa0)` then `create_text_view(text, white, 0x16)`; `text_view_set_fix_width(0x3c)` at 0x5fdf50 (immediate 60 px), `set_fix_height(0x16)`, `set_fix_size(1)`, reused hdc, transparent background.
Font size 22: "09:18" measures 57 px with msyh 22.
- Formatter `toolbar_format_time` 0x601014 (220 bytes, callers: `init_toolbar+0x478` 0x5fdefc and `toolbar_update_time_action+0x50` 0x603acc):
`tm = get_cur_date(); h = tm->hour; if (get_time_mode() == 1) { h %= 12; if (!h) h = 12; } sprintf(buf, "%02d:%02d" (0xa1c560), h, tm->min)`.
12-hour mode: hour 01–12 with a leading zero, no AM/PM anywhere in the status bar.
- Update: `toolbar_update_time_action` 0x603a7c: `search_view_group_by_id(toolbar->0x98, 0x2bc)` → id 7, `toolbar_format_time(fp+0x20)`, `text_view_set_text` (copies the string with `copy_str`, then `invalid_vg`), then `refresh_screen()` only if `get_screen_status() == 1` and `toolbar->0x54 == 0`.
**Its buffer is 8 bytes** (frame 0x30, buffer fp+0x20, saved fp at 0x28): "HH:MM:SS" (9 bytes) already overflows into the saved `$fp`.
- Callers: `toolbar_update_time_callback` 0x603fe0 (message subscriber registered by `init_toolbar` at 0x5fe9c4, reacts to message 0x186b3), and `toolbar_update_time` 0x601b08 = `send_msg(0x186a7, toolbar_update_time_action, 0)` (used by the time-setting window: `update_hour`, `update_minute`, `switch_on_click`, `on_minute_select`, `on_hour_select`, `anim_done_callback`).

### 1b. Lock screen clock faces (`ls_clock` = Lockscreen clock on/off, `dial_type` = Clock face 0–4)

`lock_screen_on_create` 0x6688f4: `ctx = calloc(1, 0x20c)` (stored in `g_lock_screen` 0xaf262c), `ctx->0 = sys_config_get_ls_dial()` (SYSCONFIG.LS_DIAL), jump table 0xa22e48 sets `ctx->0x12c` (draw function):

| LS_DIAL | Draw function | Time | Date line |
| --- | --- | --- | --- |
| 0 | `draw_dial0` 0x6693dc (digital) | "%02d:%02d" (0xa22e7c) at 0x669d6c–0x669e38, honours 12 h (hour from `ctx->0x138`, minute `ctx->0x13c`), font `ctx->0x18` = size 0x3a (58), buffer fp+0x198 (36 bytes), centred in 340 px, top 0x87 | 0x66a1dc–0x66a348: lang 0 (zh_CN only): "%02d月%02d日 %s %s" (0xa22ea0) with 下午/上午 (0xa22e90/0xa22e98); others: "%02d %02d %s %s" (0xa22ec0) = month, day, `get_text("date", week[wday])`, "PM"/"AM" (0xa22eb8/0xa22ebc); font `ctx->8` = 20; buffer fp+0x98 (256 bytes) |
| 1 | `draw_dial1` 0x66b1ac (digital, large) | "%02d:%02d" at 0x66b3e0–0x66b404 from `tm->hour` directly (**ignores 12 h**), font `ctx->0x10` = 0x50 (80), buffer fp+0x74 (**16 bytes**) | 0x66b7fc–0x66b874: "%d/%02d/%02d/ %s" (0xa22f00) = year, month, day, weekday, all languages; font `ctx->0x14` = 16; buffer fp+0x90 |
| 2 | `draw_dial3` 0x66d5c0 (digital, hour above minute) | two "%02d" (0xa22f64) at 0x66db9c (hour `ctx->0x138`, **ignores 12 h**) and 0x66dcd0 (minute), font `ctx->0x20` = 0x26 (38), buffer fp+0x74 (4 bytes) | 0x66ddb4–0x66df08: lang 0/1: "%s%d日  %s" (0xa22f4c), others "%s%d  %s" (0xa22f58) = `get_text("date", mon[mon])`, day, weekday (English gives "Dec23  Wed."); font `ctx->8`; buffer fp+0x84 |
| 3, 4 | `draw_dial2_4` 0x66c2bc (analogue, hands) | hands only (`lineSDFAABB`), minute in `ctx->0x13c` | 0x66cd44–0x66ce98, same two formats as dial 2; buffer fp+0x94 |

Tables: `week` 0xade920 (7 pointers to "sun".."sat" keys), `mon` 0xade93c (12 pointers to "jan".."dec") of the `date` language file (`res/language/<lang>/date`).
Stock bugs in dial 0: the AM/PM word is drawn on the date line even in 24-hour mode, and it is wrong at 0 h (shows PM) and 12 h (shows AM): `tm_hour < 13 && tm_hour != 0` → AM.
The clock-face fonts are created per dial in `lock_screen_on_create` (common: `+4` 26, `+0xc` 14, `+8` 20, `+0x24` 52; dial 0: `+0x1c` 28, `+0x18` 58; dial 1: `+0x10` 80, `+0x14` 16; dial 2: `+0x20` 38).

Redraw parts: `ctx->0x130` is a bit set (1 = clock part, 2, 0x14 = play info…), `view->0x8c = 1` makes the draw function run (it clears it); dial 0 repaints only the time box (`FillBitmapPartInBox` of the background, then text).

### 1c. Time and date setting screens

- `show_time_set_win` 0x57beb8: hour list 0–23 or 1–12 (`init_hour` 0x63ea48 with "%02d" 0xa1ea34, `update_hour` 0x57d828 reads `get_time_mode`), AM/PM switch `create_am_pm_switch` 0x612140 with literal "AM"/"PM" (0xa1cf00/0xa1cf04), `anim_done_callback` 0x612f4c → `update_hour_action` 0x613214.
- The "24-hour format" switch: `switch_on_click` 0x57dea8: `set_time_mode(!checked)`.
- `show_date_set_win` 0x5614f4: year/month/day wheels (`update_year_text`, `update_month_text` with month names, `update_day_text`, "%02d" 0xa1439c).
These are editors, not displays; no change needed.

### 1d. Others

- Pedometer history lists (`item_view_draw` 0x6bebc0 and 0x6c0200, `localtime`): lang 0/1 "%s %d日", others "%s %d" (month name from `mon` 0xade9f0 / 0xadea20, day); time lang 0 "%02d点%02d分" (0xa275d4/0xa276b0), others "%02d:%02d" (0xa275e4/0xa276c0), 24 h only.
- Recorder file names: `new_capture_file` 0x65a8e4 → `mystrftime` 0x65a6b0 → `strftime` (file name only, not shown as a clock).
- No date is shown in Song info, the file browser or the home screen: `get_file_create_time` 0x53fd28 only feeds the database (add/sort), and none of the language files has a date or time label outside `sysset`/`date`.
- `format_time` 0x5319bc ("%lu:" + "%02lu:%02lu"), the seek bar ("%02d:%02d:%02d", "%02d:%02d"), A-B repeat and the video/e-book `content_view_draw` "%02d:%02d:%02d" are durations, not clock time.
- `draw_time`/`draw_date` 0x634a64/0x634abc are icons of the settings list (`draw_icon`), not text.

## 2. The 24-hour setting

- Global `sysconfig` pointer 0xaf1180, field `+0x18` = time mode: **1 = 12 h, 0 = 24 h** (`get_time_mode` 0x4666a0 returns -1 when `sysconfig` is NULL; `set_time_mode` 0x4666e8).
- Stored in the SQLite table `SYSCONFIG`, column `TIME_MODE` (17th column, bound as `?17` by `bind_config` 0x49c490 at 0x49c7fc; loaded by `load_cb` 0x465130 at 0x4653c8 via `atoi`).
- Readers: `toolbar_format_time`, `draw_dial0`, the time-setting window, `bind_config`.
- Menu-language-dependent layouts exist only as `get_cur_lang()` (0x52083c, `*leng` 0xaf1520; slot index in `zh_CN zh_TW en fr de ja ko ru es hu it`, F23) checks: dial 0 (slot 0), dials 2–4 (slots 0/1), pedometer (0/1 and 0).
No numeric date order depends on the language: dial 1 is always Y/M/D, dial 0 always M D.

## 3. Refresh

- `start_system_timer` 0x469fa0 (from `main`): `create_timer_service(0x1388 = 5000 ms, 0, 0, timer_cb 0x469088)`, exec count 0x7fffffff.
At its end `timer_cb` sends message 0x186b3 (`send_msg(0x186b3, 0, 0)` at 0x469edc) when `get_screen_status() != 0` and `get_app_status() == 0`.
So the status bar clock and the lock screen are updated at most every 5 s (a new minute shows up to 5 s late), and not at all with the screen off.
The 5 s period is baked into `timer_cb` (`increase_screen_time(5000)`, `increase_sleep_time(5000)`, `not_operation_time` counts ticks; B14 also patches `timer_cb`), so it must not be changed.
- Subscribers of 0x186b3 (only immediates 0x86b3 in `.text`: `timer_cb`, `init_toolbar`, `ls_msg_handler`):
  - `toolbar_update_time_callback` → `toolbar_update_time_action` (set text, `invalid_vg`, `refresh_screen` if the screen is on);
  - `ls_msg_handler` 0x668f7c at 0x669060: if `ctx->0x13c != tm->min` → `view->0x8c = 1`, `ctx->0x130 |= 1`, `refresh_screen()`; then, if playing (status not 8 or 3), `lock_screen_update_play_status` and another `refresh_screen()` (stock does this every 5 s while playing).
- The lock screen has its own 1 s timer: `create_timer_service(1000, 0, 0, timer_service_callback 0x66ebbc)` at 0x668e34 (handle `ctx->0x1e8`), started at create (if the screen is on) and in `ls_msg_handler` at 0x6693a0; the callback (timer thread) sends `send_msg(0x186a7, timer_service_callback_action 0x66ec08, 0)`; the action (main thread) only clears `ctx->0x1ec` and, with the screen off, `cancel_timing(ctx->0x1e8)`.
So it runs once a second exactly while the lock screen is up and the screen is on.
- Timer callbacks run on the timer thread: GUI work must go through `send_msg(0x186a7, action, arg)` (as the stock code does).

## 4. Proposed patch design

### Settings block (written by m3pfix into the cave, like F24's mask word)

One helper formats every clock text with glibc `strftime` (0xac8290) from format strings in the block, so the PC tool decides everything (order, separators, YY or YYYY, seconds, 12/24 h, AM/PM text and position, leading zero) and the player code stays small:

- flags word: bit 0 status bar shows seconds (start the 250 ms tick), bit 1 lock screen shows seconds, bit 2 follow the player's 24-hour switch (else bit 3 forces 12 h);
- toolbar width byte (or patch the immediate at 0x5fdf50 directly);
- slots × 3 variants × 24 bytes, variant = 24 h / 12 h before noon / 12 h after noon (AM/PM text is a literal in the string, so it can be "AM", "de.", "오전", "上午" and stand before or after the time):
  - slot 0 status bar time, e.g. "%H:%M:%S", "%-I:%M %p"-style pairs "%-I:%M:%S AM"/"%-I:%M:%S PM";
  - slot 1 lock-screen big time (dial 0 and dial 1);
  - slot 2 dial 0 date line, e.g. "%Y-%m-%d  %%s" (the helper runs `sprintf(out, tmp, weekday)` after `strftime`, so "%%s" becomes the localised weekday from `get_text("date", week[wday])`; the AM/PM variants allow dial 0's stock "AM/PM on the date line" when the big time has no room for it);
  - slot 3 date line of dials 1–4, e.g. "%y-%m-%d  %%s";
  - optional slot 4 pedometer date/time.
4–5 slots × 72 bytes ≈ 290–360 bytes of data.
glibc 2.16 supports the GNU flags `%-I`, `%-d`, `%-m` (no padding) and `%y`; with no locale `%p` is "AM"/"PM" and `%a`/`%b` are English, so names should come from the literals or the `%%s` weekday.
Date formats: YYYY-MM-DD `%Y-%m-%d`, YY-MM-DD `%y-%m-%d`, DD.MM.YYYY `%d.%m.%Y`, MM/DD/YYYY `%m/%d/%Y`, DD/MM/YYYY `%d/%m/%Y`, YYYY.MM.DD. `%Y.%m.%d.`, YYYY. MM. DD. `%Y. %m. %d.`, YYYY/MM/DD `%Y/%m/%d`, D. M. YYYY `%-d. %-m. %Y`, YYYY年MM月DD日 `%Y年%m月%d日`.
Time: HH:MM `%H:%M`, HH:MM:SS `%H:%M:%S`, 12 h `%I`/`%-I`, AM/PM literal or none.

The "fits the menu language" button lives entirely in m3pfix: it knows which language is in which slot (F23 list plus the 27 m3pfix languages) and fills the block, e.g. en-US `%m/%d/%Y` 12 h AM/PM; en-GB, fr, es, it, pt, el `%d/%m/%Y` 24 h; de, ru, uk, be, bg, pl, tr, fi, nb, da, et, lv, is, ro, hr, sr, mk, sq, sl `%d.%m.%Y` 24 h; nl `%d-%m-%Y`; hu `%Y. %m. %d.` 24 h; cs, sk `%-d. %-m. %Y`; sv, lt `%Y-%m-%d`; ja, zh `%Y/%m/%d` 24 h; ko `%Y. %m. %d.` 12 h with 오전/오후 before the time; ca, gl `%d/%m/%Y`; id `%d/%m/%Y`.

### Code

1. `dt_fmt(buf, size, tm, slot)` (~45 instructions): variant = 24 h, or 12 h AM/PM by `get_time_mode()`/flags and `tm_hour < 12`; `strftime(tmp, 64, block + (slot*3+variant)*24, tm)`; `sprintf(buf, tmp, get_text("date", week[tm->wday]))` (harmless for strings without `%s`; buffers: see sizes below, use `snprintf` 0xac8300 with the caller's size).
2. Status bar: rewrite `toolbar_format_time` 0x601014 in place: `dt_fmt(g_tbuf, 32, get_cur_date(), 0)`, return `g_tbuf` in `$v0` (a static `.bss` buffer, because the stock caller's buffer is 8 bytes); on the first call, if flags bit 0, create the tick timer.
Callers: replace `addiu v0, fp, 0x20` at 0x603ad4 and `addiu v0, fp, 0xa0` at 0x5fdf04 with `nop` (both then pass the returned pointer to `text_view_set_text`/`create_text_view`, which copy it).
Width: `addiu a1, zero, 0x3c` at 0x5fdf50 → the width the PC tool measures for its longest string (msyh 22: "09:18:45" 88 px, "09:18 PM" 99 px, "09:18:45 PM" 130 px; there is room up to about 200 px before the right-hand icons).
3. Status bar tick (only when seconds are shown): `create_timer_service(250, 0, 0, dt_tick)`, `set_exec_count(h, 0x7fffffff)`, `start_new_job(h)` once; `dt_tick` (timer thread, ~16 instructions): `t = time(NULL)`; return if `t == last`, `get_screen_status() == 0` or `get_app_status() != 0`; `last = t`; `toolbar_update_time()` (0x601b08, which posts `toolbar_update_time_action` to the main thread).
Sending 0x186b3 itself is not needed and would also make the lock screen refresh its play info every second.
4. Lock screen seconds: in `timer_service_callback` 0x66ebbc replace the action pointer (`lui/addiu` at 0x66ebd0/0x66ebd4 → `dt_ls_action`); `dt_ls_action` calls `timer_service_callback_action` 0x66ec08, then (if flags bit 1, `find_win_by_id(0x14)`, `view = win->0->0x18`, `ctx = view->0x80`, dial 0 or 1, screen on) when `tm_sec` differs from the last drawn second: `ctx->0x130 |= 1`, `view->0x8c = 1`, `refresh_screen()` (~35 instructions).
Optionally shorten that timer to 250 ms (immediate 0x3e8 at 0x668e34; its action only clears `ctx->0x1ec`) so a second is never skipped.
Without seconds the stock 5 s message keeps working (minute compare at 0x669064).
5. In-place call sites (each a few instructions plus a branch over the now dead stock code):
   - dial 0 time 0x669d6c–0x669e38 → `dt_fmt(fp+0x198, 36, tm=0x70(fp), 1)`, `b 0x669e3c`;
   - dial 0 date 0x66a1dc–0x66a348 → `dt_fmt(fp+0x98, 64, tm, 2)`, `b 0x66a34c`;
   - dial 1 time 0x66b3e0–0x66b408 → `dt_fmt(fp+0x74, 16, 0x44(fp), 1)`;
   - dial 1 date 0x66b7fc–0x66b874 → `dt_fmt(fp+0x90, 56, 0x44(fp), 3)`;
   - dials 3/4 date 0x66cd44–0x66ce98 → `dt_fmt(fp+0x94, …, 0x44(fp), 3)`, `b 0x66ce9c`;
   - dial 2 date 0x66ddb4–0x66df08 (`draw_dial3`) → same with fp+0x84, `b 0x66df0c`;
   - optional: dial 2 hour 0x66db9c (`ctx->0x138`) through a 12 h conversion; pedometer lists.

### Widths (msyh, measured with PIL)

| Text | 22 (status bar) | 58 (dial 0) | 80 (dial 1) | 20 (date lines) | 16 (dial 1 date) |
| --- | --- | --- | --- | --- | --- |
| 09:18 | 57 | 150 | 207 | | |
| 09:18:45 | 88 | 232 | 320 | | |
| 09:18 PM | 99 | 259 | 358 | | |
| 09:18:45 PM | 130 | 341 | 471 | | |
| 9:18:45 PM | 117 | 307 | 424 | | |
| 2026-12-23 Wed. | | | | 169 | 130 |
| 26-12-23 Wed. | | | | 145 | 112 |
| 2026. 12. 23., szerda | | | | 196 | 152 |
| 23.12.2026 Mittwoch | | | | 202 | 158 |

The screen is 340 px wide: dial 0 fits "HH:MM:SS" or "HH:MM AM" but not "HH:MM:SS AM" (put AM/PM on the date line there, as stock does); dial 1 (80 px font) fits only "HH:MM" (320 px for "HH:MM:SS" is edge to edge, and 12 h with AM/PM does not fit) — the PC tool should offer seconds and AM/PM on the lock screen for dial 0 only, or dial 1 needs the 52 px font `ctx->0x24` (SelectFont at 0x66b370 → `lw v0, 0x24(v0)` when seconds are on).
Dial 1's time buffer is 16 bytes (fp+0x74, next local at 0x84): enough for "12:34:56 PM" but not for long localised AM/PM words.

### Size and caves

Code about 500 bytes (helper 180, toolbar stub with lazy timer 80, tick 80, lock-screen action 140, plus site stubs in place), data about 300–360 bytes, `.bss` about 110 bytes (tmp 64, status-bar buffer 32, timer handle, last second ×2) in the free `.bss` tail 0xb29c00–0xb29dff.
Candidate caves:

- dead after this mod's own rewrites (only this mod may use them): rest of `toolbar_format_time` 0x601014–0x6010ef (≈190 bytes after the stub), dial 0 time block 0x669d6c–0x669e3b (≈180 after the stub), dial 0 date block 0x66a1dc–0x66a34b (≈340), dials 3/4 date block 0x66cd44–0x66ce9b (≈320), dial 2 date block 0x66ddb4–0x66df0b (≈320), dial 1 date block 0x66b7fc–0x66b877 (≈100); together ≈1450 bytes, enough for code and data, but fragmented;
- unreferenced whole functions not in the HANDOFF table (checked: no `jal`/`lui+addiu` refs with `xrefs.py`, no stored pointer with `ptr.py`, no overlap with any `research/work/*/patch.json` edit): `print_audio_cue_list` 0x516e48 (1460 bytes, debug print), `print_db_list` 0x464828 (1132), `query_all_table` 0x476afc (1004); one of these holds everything in one piece;
- HANDOFF "Still free": rest of the `gapless_thread` group 0x4b0008–0x4b00d3 (204), `show_view_pager_test` rest 0x683b74–0x683bc3 (80).
No other mod patches the functions touched here (only B14 patches `timer_cb`, which this design leaves alone; F24 hooks `win_msg_handler` message 0xb1 and the Song info rows).

### Risks

- `strftime` format strings come from the PC tool; a bad string (e.g. `%s` in a time slot) is passed to `sprintf` with one argument: harmless for `%s` (the weekday) but the tool must escape literal `%` as `%%%%` and never emit other conversions after `strftime`.
- Buffer sizes are fixed by the stock frames (dial 1 time 16 bytes, dial 0 time 36 bytes, dial 2 date about 60 bytes): the helper must use `snprintf` with each site's size, and the PC tool must keep strings short (UTF-8 weekday names such as "csütörtök" or CJK take 2–3 bytes per letter).
- The status-bar width grows: check on the device (screenshot) that the icons placed after the time in layout 0x2bc are not pushed under the right-hand group; if the text is wider than the fixed width, F24 ("other text fields") would start to scroll it.
- 1 Hz status-bar refresh: one `invalid_vg` + `refresh_screen` per second while the screen is on (stock: every 5 s); the tick costs one timer-thread wake per 250 ms also with the screen off unless it cancels itself (could mirror the lock screen: `cancel_timing` when the screen is off and restart from the next 0x186b3).
- Lock-screen seconds redraw only the time box on dial 0; on dial 1 the time part repaint also goes through `FillBitmapPartInBox` (check flicker on the device).
- `get_cur_date` returns glibc's shared static `struct tm` (also `localtime`): the helper must not call `gmtime`/`localtime` between reading and formatting, and the timer thread must only call `time()`.
- A 1000 ms tick that is not phase-locked to the RTC second skips or repeats a second now and then; the 250 ms tick with "changed second" check avoids it.
- Dial 0's stock AM/PM bug (0 h → PM, 12 h → AM, shown also in 24 h) disappears with the date-line slot; the time-setting window's "AM"/"PM" labels stay English.
- Released-version rule: the stock bytes of all touched sites are kept in the spec, so the mod is a normal on/off switch with recognised old forms.
