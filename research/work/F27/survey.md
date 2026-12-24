# Lock screen time box, status-bar battery, song panel switches (FW1.1.1 player, static)

Scratch: `lsui_asm.py` (assembles the proposed words with the repo's masm), `*.txt` disassembly dumps.

## 1. Time and date boxes per face

| Face | Draw | Time box | DT flags | Date box |
| --- | --- | --- | --- | --- |
| 0 | `draw_dial0` | `SetRect(ctx+0x140, 0, 0, 0xa1, 0x54)` at 0x669e3c..0x669e5c (immediate 0xa1 = 161 at 0x669e58), `caculate_text_size(hdc, text, rect, 1)` = `DrawTextEx2(.., DT_CENTER\|DT_CALCRECT)` (only sets bottom; width stays 161), then rect x = (340-w)/2 .. (340+w)/2, y 0x87; `DrawTextEx2(.., 0x21 = DT_CENTER\|DT_SINGLELINE)` at 0x669f44, clipped to the rect | 0x21 | 0x66a34c: rect 0..0x7fffffff, calc with 0x20 (true text width), x = (340-w)/2-1 .. +1, y 0xdb, flags 0x25: already text-wide and centred in 340 |
| 1 | `draw_dial1` | rect 0..0x7fffffff, `get_draw_text_size` (true width, after F25's `d1_font` 52 px switch), x centred in the view width (0xdc(fp) rect, 340) at 0x66b464..0x66b4c8 | 0x24 | 0x66b878: same, true width, centred in the view, y 0xa5 |
| 2 | `draw_dial3` | two 2-digit boxes: hour (0x35,0x56)-(0x6e,0x94), minute (0x90,0x56)-(0xc4,0x94), flags 0 | 0 | 0x66dd88: true width (0x66df48), centred in the view, y 0x9f, 0x21 |
| 3, 4 | `draw_dial2_4` | hands only | | 0x66cd34: true width, centred in the view, y 0x9f, 0x21 |

The time erase of face 0 (`FillBitmapPartInBox` at 0x669c80 / 0x669d64) is already x 0, width 0x154 (whole width) for the previous rect's rows, so a wider rect needs nothing else.
So only face 0's time is cut: the 161 px box fits "HH:MM" (150 px at 58) but not "HH:MM:SS" (232).
All date lines already get their true width and are centred in 340; a date wider than 340 px is cut by the screen only.

Fix (one word, also fine for stock):

```text
0x669e58 (file 0x269e58)  addiu a3, zero, 0xa1   a1000724  ->  addiu a3, zero, 0x154   54010724
```

Optional font fallback (14 words, 56 bytes, e.g. in the query_all_table cave): F25's `t_d0t` continues at `d0_font` instead of 0x669e3c:

```text
d0_font: lw v0,0x1e4(fp); lw a0,0x88(v0); jal get_draw_text_width 0x541714; addiu a1,fp,0x198
         sltiu v0,v0,0x155; bnez v0,d0_end; nop
         lw v0,0x1e4(fp); lw a0,0x88(v0); lw v0,0x58(fp); jal SelectFont 0xac8340; lw a1,0x24(v0)   ; 52 px
d0_end:  j 0x669e3c; nop
```

## 2. Status-bar battery

- Toolbar: `create_relative_layout(340, 33)` at toolbar+0x98, own draw `toolbar_view_draw` 0x602a34, group draw `relative_layout_draw` -> `def_draw` (draws every visible child every time, no invalid check).
- Children (`relative_layout_add_child(layout, view, rule, anchor, align, pos)`): battery image view id 1 (1,0,3,3: right edge, x = 340-1-w, centred vertically), linear layout 0x2bc [home icon id 8 hidden, clock id 7] (1,0,1,1: left edge), volume text id 2 left of id 1, speaker id 3 left of id 2, the icon layout left of id 3.
  The battery position does not depend on the clock width.
- `text_view_draw` clips its blit to its own box +2 px (0x699db8), so neither the wider clock nor an F24-scrolled text (volume "100" overflows its 28 px) can paint over the battery.
- `image_view_on_draw` 0x68fd0c returns only when its rect is empty; `image_view_on_measure` 0x6902a4 sizes it from the fixed BITMAP (use_fix) or the normal BITMAP: the battery vanishes only if its BITMAP is empty.
- Paths that set the battery: `toolbar_update_battery` 0x60354c (path from `toolbar_get_batter_icon_path`, use_fix 0, invalid 7), charging animation `toolbar_battery_charging_cb` -> `toolbar_load_charging_battery_icon` (5 frames, toolbar+0x10c) + 1 s `create_timer(timer_handler 0x600efc)` -> `toolbar_update_charging_battery` 0x6039d4 (fix bmp toolbar+0x10c+32*i, invalid 4); `toolbar_battery_not_charging_cb` 0x600074 (cancel, post unload, then post update_battery), `toolbar_battery_full_charging_cb` 0x5ff4f4 (cancel, post update_battery(5), post unload).
- `cancel_timer` joins the timer thread, so no animation step can arrive after the unload.
- Remaining stock gap: `not_charging_cb` posts the unload before `toolbar_update_battery`; a draw between them shows an empty frame (one frame only).
- Frames icon_stu_battery0..5 are all 34x17 and visible.
- F24 and F25 found not to touch the battery or its position.
- Not explained statically; check on the device: `adb shell grep -n -E "charging cb|not charging|stop animation|battery full|cancel timer|load charging icon" /data/userfs/app.log | tail -40` around the time it vanished, and a screenshot of the status bar then.

## 3. Song panel and controls

- Song view: `lock_screen_song_info_view` 0x670450, id 0xa, 334x167, placed at (3, 317) by `content_on_layout` 0x667af8; draw `song_info_on_draw` 0x6711dc (panel and title/artist in its own DC); children prev id 1 (14,90), next id 2 (263,90), play/pause id 3 (132,83), click `btn_click` 0x670e98, long press prev/next.
- Created visible; hidden (`+0x9c = 0`) at 0x6674c0 when `get_play_status()` is 3 or 0; never shown again by stock code.
- Face 0 also draws a panel background `icon_tableplay_bg.png` (334x167) when playing (`lock_screen_on_create` 0x668bc0: ctx+0x48, ctx+0x134 = 1) and title/artist itself (0x66aa58..0x66aed0); face 1 draws title/artist at 0x66c0d8.
- `change_info_view_visiable` 0x668ec0 hides the three buttons when playback stops.
- While playing, `on_resume` limits the unlock swipe to y < 317 (`lock_set_sideBack_y` 0x667e1c).
- Hidden views get no touch (`search_focus_child_view` 0x60fb34, `def_touch_event_handler` 0x60fc88 test +0x9c).

### Design

`ls_status` returns 3 ("stopped") when HIDE_SONG, else tail-calls `get_play_status`; every display decision of the lock screen then takes its stock "nothing playing" path.
`ls_any` does the same for HIDE_SONG or HIDE_CTRL (only for the swipe limit).
`ls_ctrl` hides the three buttons at creation when HIDE_CTRL.

Cave: `query_all_table` 0x476afc (1004 bytes, no jal, no address pair, no stored pointer, not in any patch).
0x476afc flags word (bit 4 0x10 HIDE_SONG, bit 5 0x20 HIDE_CTRL), code from 0x476b00 (`lsui_asm.py`).

| Site | Stock | New | Effect |
| --- | --- | --- | --- |
| 0x667494 | `jal get_play_status` d409130c | `jal ls_status` c2da110c | song view hidden at creation |
| 0x667e94 | d409130c | `jal ls_any` c0da110c | no swipe limit |
| 0x668bd8 | d409130c | c2da110c | face 0 plain background |
| 0x6690b8, 0x66919c, 0x669320 | d409130c | c2da110c | `ls_msg_handler`: 5 s tick, play change, screen on |
| 0x66a4d4, 0x66aa40 | d409130c | c2da110c | face 0 title/artist |
| 0x66be48, 0x66bf58, 0x66c02c | d409130c | c2da110c | face 1 title/artist |
| 0x670680 | `jal destroy_theme_lock_screen` 1bbc130c | `jal ls_ctrl` ccda110c | buttons hidden |

Each replaced call is the second of a stock pair "== 8 -> stopped; == 3 -> stopped" (0x667494 is the single "== 3 -> hide" test), so returning 3 is the stopped path.
