# Instant lock screen: survey notes (FW1.1.1 player)

Static analysis only (no device access).
Helper: `sketch.py` in this folder assembles and disassembles the proposed words (`sketch.out` is its output).
All VAs are code VAs (file offset = VA - 0x400000) unless marked as data (`.data` segment: VA 0xad9000 is file 0x6c9000).

## 1. How the lock screen is shown today

### Entry points

There are exactly two callers of `show_lock_screen` (0x666ee0, `lock_screen.c`):

- `power_key_screen_action` 0x4a0540 (`pow_handler.c`), call at 0x4a0974.
  Path: app status not 3 or 4; `get_screen_status()==1` (0x4a074c); app status not 1 and not 2; then if `get_enable_lock_screen()` (sysconfig+0x28, the "Lockscreen clock" switch) and `get_lock_screen_status()==0` (app_data+0x80): `set_backlight_zero` (0x4a096c), `show_lock_screen` (0x4a0974), then `lcd_screen_off(0)` (0x4a0b6c).
  So the power key builds the lock window first, with the backlight already at zero, then switches the screen off.
  With the screen off, the same function (0x4a0dfc on) only switches the screen on (`set_backlight_normal`, `set_screen_status(1)`, `send_msg(0x186b2)`); the lock window is already there.
- `show_lock_screen_wrap` 0x46a428 (only `show_lock_screen(a0)`), posted by `timer_cb` 0x469088 at the screen timeout: 0x46926c `get_enable_lock_screen` and 0x46927c `get_lock_screen_status==0` then `send_sync_msg(0x186a7, show_lock_screen_wrap, 0)` (0x4692a4), and in every case `send_msg(0x186a7, screen_off_action, 0)` (0x4692c4; `screen_off_action` 0x46a4a4 = `set_backlight_zero`, `set_screen_status(0)` unless app status 3).

`enter_lock_screen` 0x634e30 is not a "show": it toggles the Lockscreen-clock setting (quick item in `init_items`/`get_item` 0x6361e0), saves the config and refreshes.
`fn_EnterLockScreen` 0x6774c8 belongs to another module (keyboard object, `fn_LcdScreenOff` delayed task); not used.

### `show_lock_screen` 0x666ee0 (3096 bytes)

It returns 0 without showing anything when:

- `check_scanning()` (byte `is_scanning` 0xaf1495) is set (0x666f0c);
- window 0x14 already exists (`find_win_by_id(0x14)`, 0x666f2c; logs "lock screen have been showed");
- `get_usb_conn_type()` is 2, 3 or 4 (0x6670fc, 0x6672b4..0x6672dc; USB modes);
- `get_recorder_status()` is 1 or 2 (recording, 0x6672f0..);
- `get_app_status()==2` (0x66732c);
- `bluetooth_get_sink_status()` (`service`+0x74, 0xaf40c4) is not 3 (0x667350; Bluetooth receiver mode active).

It does not check `get_enable_lock_screen`, the screen state or the backlight: it works with the screen on.
It builds the window with `create_side_back_window` (0x667374): `+0x18 = lock_screen_on_create` (0x6688f4), `+0x40 = 0x14` (window id 0x14 = `ID_WIN_LOCK_SCREEN`), `+0x60 = 1`, `+0x50 = ls_msg_handler` (0x668f7c), resume/remove/pause and side-back scroll callbacks (`on_resume` 0x667e58, `on_remove` 0x667d9c, `on_pause` 0x66e544, `start_sideback_callback` 0x66e4a0, `end_sideback_callback` 0x66e4f4), the song-info view (`lock_screen_song_info_view`), battery icon and text views, a memory DC.
Then (0x6678c4): `if (is_ui_thread()) show_window(win); else send_sync_msg(0x186a7, show_window, win);` and returns 1.
So it is safe from the UI thread (a click handler) and from other threads.

`lock_screen_on_create` 0x6688f4: loads the dial from `sys_config_get_ls_dial` (dial 0..4 via a jump table: `draw_dial0..3`, `draw_dial2_4`), fonts, battery listeners (`bind_listener` 3/4/5), `set_lock_screen_status(1)` (0x668dc4), two timer services; the clock timer is started at once only if `get_screen_status()==1` (0x668e78..0x668e9c), otherwise when the screen-on message arrives (`ls_msg_handler`).
With the screen on (our case) the clock runs immediately.

`on_resume` (0x667e58): `basic_side_back_set_x_threshold(win, 0x154)` (the whole 340 px width), `set_basic_vaild_sideBackY(lock_set_sideBack_y)` unless playing, `refresh_screen`, `toolbar_unshow`.
`on_pause` 0x66e544 sets the threshold back to 0x1e; `on_remove` 0x667d9c calls `toolbar_show` (and `play_win_show_control_view` if the window below is 1).

### Dismissal

Unlock is the side-back gesture (a swipe to the right, starting anywhere since the x threshold is 340).
The window's `content_view_destroy` (0x6681b4, not the other functions of the same name) frees fonts, bitmaps and timers, clears `g_lock_screen` (0xaf262c), calls `set_lock_screen_status(0)` (0x668854), then shows the Home screen only if none of windows 2 (home), 0x1e, 0x13 exists (`show_m5_home_win`, or `show_init_language_win` without a language table).
So after unlocking, the window that was below (Home, Settings, ...) is back on top.
The Play/Pause key keeps working while locked (`on_enter_key_pree` 0x49eaec checks `get_lock_screen_status` and pauses/resumes).
While the lock window exists, the power key only switches the screen off/on (`get_lock_screen_status()!=0` skips `show_lock_screen`), and the timeout posts only `screen_off_action`.

### Calling it from a click

Touch clicks run on the UI thread (`main_msg_handler` → `dist_message` → root view → view click), like every stock home click (`show_settings`, `show_file_browser_win`, ... all call `show_window` directly).
A direct `jal show_lock_screen` (0x666ee0) from a click handler is therefore safe; no message posting is needed.
No backlight change is needed (the power key's `set_backlight_zero` only hides the build before the screen goes off).
The result is ignored; when a stock condition refuses (scan running, USB mode, recording, Bluetooth receiver), the tap does nothing, as the power key would.
It also works with "Lockscreen clock" off (the window does not check the setting); the power key and the timeout then still do not lock.
Window 0x14 is the window B12 treats specially (it sets its own bottom zone); unchanged stock behaviour.
Not checked on a device: whether the fling message (0x186ac) that may follow the click reaches the new lock window and does anything (a side-back gesture needs a touch-down, so most likely nothing).

## 2. Home screen item (id 9)

### How the home tables work (F3/F12)

`main_item_draw` 0x5ad4d4 (icon table use at 0x5ad580), `main_item_click` 0x5adac4 (table at 0x5adafc), `main_item_get_name` 0x5adef8 (table at 0x5adf2c).
Each dispatches `switch (view->+0x84)` with `sltiu 9` through a 9-word table of code-block addresses: icon 0xa17d40, click 0xa17d6c, title 0xa17e2c (file = VA - 0x400000).
The index is the slot (1..8), not the item; m3pfix's "item id" is only the stock column of `HOME_STOCK` whose block addresses it writes into the slot's entry.
So a new item needs no table extension and no new slot: item 9 is just three new code blocks; for a slot holding item 9, m3pfix writes their addresses into that slot's three entries.
The default case and the dead-case idea are not needed (and the default title returns NULL, which would crash the draw).

Block contracts (all inside the caller's frame, `$fp` valid):

- Icon block: the BITMAP at `0x38($fp)` is zeroed (0x5ad544) and `init_theme_home` already ran; the block must `load_bmp(fp+0x38, path)` and jump to 0x5ad6cc (`destroy_theme_home`, then draw).
  A failed load leaves the bitmap zero and nothing is drawn (`load_image_ex` checks `access` first; MiniGUI skips a zero bitmap), so a missing picture file is harmless.
- Click block: do the action, jump to 0x5adc54 (returns 1).
- Title block: store a `char *` in `0x18($fp)`, jump to 0x5ae064 (returns it); it must never be NULL.

### Icon

No 96 x 96 lock picture exists in the theme.
`res/theme/theme1/home/` has the eight item pictures (96 x 96, `btu_home_counter.png` etc.) and `img_home_bg.png`; `lock_screen/` has only dial parts, battery and play pictures; the only lock symbol is `sys_set/icon_list_Lockscreenclock_n.png` / `_p.png` (24 x 24, clock with padlock, System settings row icon).
Recommended: m3pfix writes its own picture, as B15 does for `/usr/project/res/m3pfix_cover_too_large.png` (`player_patch.c` 361..387: push to /tmp, md5 check, `cp` + `mv`), for example `/usr/project/res/m3pfix_lock96.png` (96 x 96, home style: rounded square like the others).
Fallback if the file is missing: blank tile, the item still works.
Alternative without a new file: load the 24 x 24 `sys_set/icon_list_Lockscreenclock_n.png` by absolute path (tiny on the home grid; not recommended).

### Title

There is no "Lock screen" key in the home module.
Existing keys mentioning the lock screen: `sysset:ls_clock` ("Lockscreen clock", present in all 13 stock folders: de "Sperrbildschirm-Uhr", es "Pantalla de bloqueo", fr "Horloge d'écran de veille", it "Orologio blocco-schermo", ja, ko, ru "Часы экрана блок.", th, zh_CN "锁屏时钟", zh_TW; cz/po have the English text) and in every m3pfix player language pack (`resources/m3pfix-player-*.txt`, 28 files, hu "Óra a zárolt képernyőn"); `pic_tips:change_lock_pic` ("Set as lockscreen wallpaper", mostly untranslated).
Strings in the binary: `"sysset"` 0xa14ac0, `"ls_clock"` 0xa14b7c, `"home"` 0xa17e08, `"settings"` 0xa14a94.
`get_text(module, key)` 0x51fad0: a missing module file returns NULL every time (0x51febc, no caching); a missing key returns NULL on the first lookup of the module (0x51fe30 checks) but crashes on later lookups (cached path 0x51fe80..0x51fe90 dereferences `map_get_` without a check).
Therefore a new key in an existing module (home/settings) is unsafe unless every language folder on the device has it.
Options:

1. Zero-risk: `get_text("sysset", "ls_clock")` ("Lockscreen clock").
   Drawback: the same title as the on/off switch in System settings, which can confuse.
2. Better title, still crash-safe: a new module file (for example `res/language/<folder>/m3pfix` with `"lock_now":"Lock screen"`) written by m3pfix into every folder, and the code falls back: `t = get_text("m3pfix","lock_now"); if (!t) t = get_text("sysset","ls_clock");`.
   A missing module file returns NULL without caching, so the fallback always works; the file is only ever read by this code, so it cannot lack the key unless damaged.
   Costs 5 more words and the strings `"m3pfix"`/`"lock_now"` (16 bytes), plus a language write path for all 13 stock folders and the installed m3pfix languages; not verified how `load_lng_res` 0x51fef4 reports a missing file (assumed -1 → NULL as at 0x51fdc4).

### Proposed blocks (option 1; assembled in `sketch.py`, cave 0x4b0008)

```text
icon  0x4b0008: lui a1,0x4b; addiu a1,a1,0x4c        ; "/usr/project/res/m3pfix_lock96.png" at 0x4b004c
      0x4b0010: jal load_bmp (0x53b898); addiu a0,fp,0x38
      0x4b0018: j 0x5ad6cc; nop
click 0x4b0020: jal show_lock_screen (0x666ee0); nop
      0x4b0028: j 0x5adc54; nop
title 0x4b0030: lui a0,0xa1; addiu a0,a0,0x4ac0       ; "sysset"
      0x4b0038: lui a1,0xa1; jal get_text (0x51fad0); addiu a1,a1,0x4b7c   ; "ls_clock"
      0x4b0044: j 0x5ae064; sw v0,0x18(fp)
path  0x4b004c: 36 bytes
```

17 words + 36 bytes = 104 bytes, ends at 0x4b0070 (inside the 204 free bytes 0x4b0008..0x4b00d3).
Table words for item 9: icon 0x4b0008, click 0x4b0020, title 0x4b0030.

### What m3pfix needs for item id 9

- `HOME_ITEM_NAMES[9] = N_("Lock screen")`; a constant for the number of items (9) separate from `HOME_SLOTS` (8); `home_valid` must accept ids up to 9 (today `order[s] > HOME_SLOTS` rejects 9), still each at most once and Settings present (with 9 items and 8 slots at least one item is always hidden).
- `HOME_STOCK[t][9]` = 0x4b0008 / 0x4b0020 / 0x4b0030 (they are not "stock", so better a separate `HOME_EXTRA` column).
- `home_write`: write the cave bytes (104 bytes at file 0xb0008) when any slot holds 9, restore the original dead bytes otherwise (same pattern as the empty-slot stub `HOME_STUB_*` with `any_empty`); the picture file is written only when item 9 is used (or always; it is harmless).
- `home_read`: map the click word 0x4b0020 to id 9, accept the cave bytes as either original or new (new required when 9 is in the order), check the icon/title words as for the others.
- `mask_patch_regions`: also zero the cave range 0xb0008..0xb006f.
- UI (`main.c` 539..582, 1430): the hidden-items list loops `id=1..HOME_SLOTS` and must run to 9; the drag code `HOME_SLOTS+id` still works (9..17 >= 8).
- Column parity (`id & 1`) and margins belong to the slot, so item 9 can stand in any slot.
- Released-bytes rule: nothing stock or already released changes meaning; old orders (ids 0..8) are read as before.

## 3. Settings menu (top level, `m5_setting_win.c`)

### Structure

- `show_settings` 0x56c014: `init_theme_setting`; details = calloc(1, 0x80) (four BITMAPs of 0x20 bytes); adapter = calloc(1, 0x3c) with `+0 get_setting_count` 0x56c1d4, `+4 get_setting_item_view` 0x56c228, `+8 bind_setting` 0x56c364, `+0xc get_item_view_height` (0x56c3bc, 0x4c = 76 px rows), `+0x34 settting_adapter_destroy`; `load_setting_bmp(details)`; `create_scroll_list_view(rect 0,0,340,0x2ff)`; `create_title_container_win(get_text("settings","settings"))`; window id 0x27; `setting_win_msg_handler`, `destory_setting`, `on_lang_change` 0x56cc44 (only re-sets the window title).
- Count `get_setting_count` 0x56c1d4: `is_file_exit("/mnt/sd_0/M3Pro20200418.bin") ? 4 : 3` (li at 0x56c200 = 4, 0x56c20c = 3).
- Rows (`+0x84` set by `bind_setting`): 0 Update Media lib (`show_scan_setting_win`), 1 Play settings (`show_play_settings`), 2 System settings (`show_system_settings`), 3 factory `tool` (only with the SD file: `show_main_test`, documented in `docs/factory-test-menu.md`, keep it).
- Titles (`item_view_draw` 0x56c634): data arrays `title` 0xade830 (file 0x6ce830: update_ml, play_settings, sys_settings) and `title_with_tools` 0xade83c (file 0x6ce83c: the same three + "tool" 0xa14a8c); rows 0..2 `get_text("settings", key)`, row 3 the raw string "tool"; `is_file_exit` is called at every draw (0x56c824).
  Note: `title` has only 3 entries; `title[3]` reads `title_with_tools[0]`.
- Icons (`draw_item_view_bitmap` 0x56c9f4, called at 0x56c7c0): details+0x60 for row 0 (`get_tset_scan`, `setting/icon_list_updatesong.png` 46 px), +0x20 row 1 (`get_tset_ps`, `icon_play_setting.png` 52 px), +0 rows 2..3 (`get_tset_ss`, `icon_sys_setting.png` 52 px); a row >= 4 would use an uninitialised pointer.
  `load_setting_bmp` 0x56c418 also loads details+0x40 from `get_tset_bt` = `setting/icon_bt_setting.png`, which does not exist in the theme and is never drawn: a free, already-allocated, already-unloaded (`unload_setting_bmp` 0x56c4d8) bitmap slot.
  Row icons are 52 x 52 pink circles with a white symbol.
- Click `on_item_click` 0x56c550: if/else chain on the row; row 3 checks the SD file again and calls `show_main_test`; any other row branches to 0x56c614 (a `nop`) and returns.

### Proposed fourth row (in place, no cave; words checked in `sketch.out`)

Rows become: 0 Update Media lib, 1 Play settings, 2 System settings, 3 Lock screen, 4 `tool` (only with the SD file).

| VA | File | Old | New | Purpose |
| --- | --- | --- | --- | --- |
| 0x56c200 | 0x16c200 | `04000224` li v0,4 | `05000224` li v0,5 | count with the SD file |
| 0x56c20c | 0x16c20c | `03000224` li v0,3 | `04000224` li v0,4 | count |
| 0x56c5a8 | 0x16c5a8 | `03000324` li v1,3 | `04000324` li v1,4 | the factory row is row 4 |
| 0x56c614 | 0x16c614 | `00000000` nop | `b89b190c` jal 0x666ee0 | row 3 (the out-of-range exit) calls `show_lock_screen`; the stock `nop` at 0x56c618 is the delay slot, and the two branches of the tool block land on 0x56c618, after the call |
| 0x56c47c | 0x16c47c | jal get_tset_bt; nop | lui v0,0x57; addiu v0,v0,-0x3744 | details+0x40 loads our 52 px picture (path 0x56c8bc) |
| 0x56c818..0x56c8df | 0x16c818 | title code (50 words) | 24 words + 17 free + path | rows 0..2 `get_text("settings", title_with_tools[row])`, row 3 `get_text("sysset","ls_clock")` (or option 2 above), row 4 "tool"; no `is_file_exit` per draw; path `"/usr/project/res/m3pfix_lock52.png"` at 0x56c8bc..0x56c8df |
| 0x56ca30..0x56caa7 | 0x16ca30 | icon dispatch (30 words) | 17 words + nops | row 0 +0x60, 1 +0x20, 2 +0, 3 +0x40, 4 +0 |

Total 7 sites, 344 bytes, all inside the five functions of this file.
No branch from outside enters the rewritten ranges (they are internal to `item_view_draw` and `draw_item_view_bitmap`); the targets 0x56c8e0 and 0x56caa8 are kept.
A missing `m3pfix_lock52.png` leaves a blank icon (calloc'd bitmap, failed load) and the row still works.
Overlap check: no spec in `research/work/*/patch*.json` and no site in `src/mods.c` touches 0x56c000..0x56cd90, 0x4b0008..0x4b00d3, the home functions 0x5ad4d4..0x5ae080 or `show_lock_screen`; F3/F12 only touch the home tables and the 0x530b28 stub.

## 4. Patch design summary

- Home item (part of the home order editor, no switch of its own): 104 bytes in the free rest of the dead `gapless.c` group, 0x4b0008..0x4b006f (HANDOFF "Still free": 0x4b0008..0x4b00d3, 204 bytes; `end_gapless`/`start_gapless` have no callers and no stored pointers, F1 uses up to 0x4b0007).
  With option 2 titles: about 124 bytes.
- Settings row (a mod switch of its own, for example "Lock screen in Settings"): 344 bytes in place in `m5_setting_win.c`, no cave.
- Two PNG files written by m3pfix (B15 pattern): 96 x 96 for Home, 52 x 52 for Settings (or one 52 px picture for Settings plus a 96 px one for Home; MiniGUI does not scale here: `draw_item_view_bitmap` passes the bitmap's own size).
- Optional language module file (option 2) for a proper "Lock screen" title in every language.
- Other free caves if needed: `show_lrc_view_test` 0x67fff0..0x68005f (112 bytes; no callers, no stored pointer; not in the HANDOFF table yet; the `SetRect` at 0x680060 after it is live, do not touch), `show_view_pager_test` rest 0x683b74..0x683bc3 (80 bytes), `show_side_back_test` rest 0x682fc8..0x682fef (40 bytes).
  Do not use the `show_main_test` / display / touch / other test windows: they are live through the SD-file factory row.

### Risks and open points

- `show_lock_screen` refuses silently in the stock cases (scan, USB modes 2..4, recording, app status 2, Bluetooth receiver); the tap then does nothing.
- Title option 1 duplicates the System-settings switch name "Lockscreen clock"; option 2 needs a language-file write path for all folders.
- After the tap the user sees the lock screen with the screen on; it times out and the power key behaves as when locked by the power key; the unlock swipe returns to the window below (Home or Settings).
- Untested: a stray fling after the click reaching the lock window; lock window behaviour on first show with the screen on (`lock_screen_on_create` starts the clock timer, as designed for screen-on, so expected fine).
- The settings mod changes the row layout for the factory row (now row 4, still `tool`, still gated by the SD file); `docs/factory-test-menu.md` says "a fourth row", which would become the fifth with the mod on.
- `get_text` crash on a missing key in a cached module (S1 open question) is now confirmed from the code (0x51fe80..0x51fe90 has no NULL check; the first lookup at 0x51fe30 has one); a missing module file is safe (NULL, not cached).
