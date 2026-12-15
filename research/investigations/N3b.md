# N3b — Settings that reach song.db only at a normal power-off

← [Research index](../README.md)

## Status

Root cause found.
Fixable with one general binary patch: two edits (one function rewritten in place, one code cave) and 12 bytes of free `.bss`.
Designed, generated and checked by instruction-level emulation; on the device since 2026-12-11.

Checked on the device on 2026-12-13 (read-only copies of `song.db` before and after): the owner changed the volume with the keys, the play mode on Now Playing, Balance inside Play settings and the screen-off time inside System settings, stayed in the menus and waited about 15 s.
All four reached `song.db` without a power-off: `MEM_VOL` 30 → 32, `PM` 1 → 3, `BALANCE` 0 → −4, `LIGTH_ON_TIME` 120 → 60; `app.log` shows two `save_sys_config` blocks 15 s apart, each followed by `sync_data`.
The menu has no item called "Backlight time"; `LIGTH_ON_TIME` is the screen-off time.
Not yet run: the stop-and-restart check (step 3), the negative test (step 4), the held volume key (step 5) and the idle hour (step 7).

## Findings

### Where the settings live and how they are saved

The settings are kept in RAM and written to `/data/userfs/song.db` only by explicit save calls.

- `struct sys_config` (pointer `sysconfig` 0xaf1180, 0x70 bytes) → table `SYSCONFIG`, written whole by `save_sys_config` (0x499928, `bind_config` 0x49c490, then `sync_data` = `fsync` of `song.db`).
- `struct play_config` (pointer `p_config` 0xaf1130, 0x40 bytes) plus `app_data->vol` (+0x54) and `app_data->bt_vol` (+0x5c) → table `PLAYCONFIG`, written whole by `save_play_config` (0x4902b8, `bind_config` 0x492274; no `sync_data`).
- `save_config` (0x642954) is `save_play_config` + `save_sys_config`; its only caller is `power_off` (0x63fc7c), which runs it from the shutdown window and then cuts the power through the PMU.
- The Bluetooth on/off state → table `BT_STATUS`, written only by `bluetooth_save_last_status` (0x474c18), called from `show_shutdown` and from the crash signal handler `app_signal_handle` (SIGKILL cannot be caught).
- The resume point → table `MEMORY_PLAY`, written by `save_memory_play` only in `show_shutdown` and before a firmware update.
- Written at once by their own code (direct SQL): `LANGUAGE` (`change_select_language`), `EQ_CONFIG` (`save_select_pre_deter_eq`), `CUSTOM_GAIN` (`save_custom_eq`), `LIKE_SONG`, the play lists (`LIST_SONG`, song lists), `BT_PAIRED_DEVICES`, `SCREENSGSHOU_PIC` (`save_screenshot_canshu`).
- Date and time go to the RTC at once (`set_time` → `write_rtc`).

Stock quirks found on the way (not changed by N3b):

- `SYSCONFIG.SLEEP_TIME` is always written as 0 (constant in `bind_config`), so the sleep timer never survives a restart, by design.
- `PLAYCONFIG.DAC_MODE` is always written as 0; the "Performance" window is not in the M3 Pro's Play settings list.
- `THEME_SUP`, `LC_SUP`, `SONG_NAME`, `COVER`, `LRC`, `SUP_BTN`, `LANGUAGE` and `FONT_SIZE` of `SYSCONFIG` are written as constants (0 or 1); the language lives in its own table.
- Leaving Bluetooth receiver mode sets the backlight time to level 5 and the lock screen on (`enter_bluetooth_mode_action` 0x6ba554), overwriting the user's values in RAM.

The database handle is reference-counted: `get_db` (0x475018) and `release_db` (0x476130) hold the mutex at `DB+0x18` only around open/close and the counter, and `get_db` reopens the database whenever it is closed.
SQLite is built with `THREADSAFE=1` (serialized) and `DEFAULT_SYNCHRONOUS=2` (full), so every committed write is on the file system; a `kill -9` loses only what was never written, and the page cache survives it.

### The settings windows

The top-level Settings menu (`m5_setting_win.c`, `on_item_click` 0x56c550) opens Play settings (`show_play_settings`), System settings (`show_system_settings`) and Update media library (`show_scan_setting_win`).
Play settings and System settings are root lists; each item opens a sub-window with the root's `notify_*_setting_value` as callback.
Every sub-window handler calls its setter, then the callback, which only sets a redraw flag (`item+0x8c = 1`; `notify_system_setting_value` 0x56db6c, `notify_setting_value` 0x5587c8).
The roots save when they are destroyed: `root_view_destroy` (0x56d210) calls `save_sys_config`, `play_setting_win_destroy` (0x558768) calls `save_play_config`.
So a sub-window choice is in RAM only until the user leaves Play settings or System settings, and a choice made anywhere else is in RAM only until a normal power-off (or until one of the roots is closed, which writes everything).

### Settings table (stock FW1.1.1)

"Window close" means: when the Play settings or System settings root is left.
"Power-off" means: only at a normal power-off, or as a side effect of a later save of the same table.

| Setting (column) | Menu path / where it changes | Setter | Saved today | Save function |
| --- | --- | --- | --- | --- |
| Auto update (`SYSCONFIG.UML`) | Settings → Update media library | `set_uml_mode` | Power-off (stock); at once with N3 | `save_sys_config` |
| Brightness (`LIGHT_LEVEL`) | System settings → Brightness | `set_light_level` (final value) | Window close | `save_sys_config` |
| Brightness | Status bar brightness slider | `set_light_level` (`toolbar_brightness_view.c`) | Power-off | `save_sys_config` |
| Backlight time (`LIGTH_ON_TIME`) | System settings → Backlight time | `set_bn_time_by_level` | Window close | `save_sys_config` |
| Power-off timer (`PS_TIME`) | System settings → Power saving | `set_spt` | Window close | `save_sys_config` |
| Sleep timer (`SLEEP_TIME`) | System settings → Sleep time | `set_sleep_time` | Never (always written 0) | — |
| USB mode (`USB_MODE`) | System settings → USB mode | `set_usb_mode` | Window close | `save_sys_config` |
| Vehicle mode (`VEHICLE_MODE`) | System settings → Vehicle mode | `set_vehicle_mode` | At once | `save_sys_config` |
| Recording quality (`RECORDER_QUALITY`) | System settings | `set_recorder_quality` | Window close | `save_sys_config` |
| Lock screen (`LOCK_SCREEN`) | System settings → Lock screen | `enable_lock_screen` | Window close | `save_sys_config` |
| Output (`OUTPUT`) | System settings → Output | `set_output_mode` | Window close | `save_sys_config` |
| Volume key function (`VOL_KET_ON`, `VOL_KET_OFF`) | System settings → Volume keys | `set_vol_key_screen_on/off` | At once | `save_sys_config` |
| 12/24-hour clock (`TIME_MODE`) | System settings → Time | `set_time_mode` | Window close | `save_sys_config` |
| Date and time | System settings → Time, Date | `set_time`, `set_time_of_day` | At once (RTC) | `write_rtc` |
| Language (`LANGUAGE` table) | System settings → Language | `change_lang` | At once | `change_select_language` |
| Theme (`THEME_ID`) | Theme window | `set_theme_id` | At once | `save_sys_config` |
| Theme / lock-screen picture (`THEME_PIC_PATH`, `LOCK_SCREEN_PIC_PATH`, `IS_*_PIC`, `SCREENSGSHOU_PIC`) | Pictures → set as theme / lock screen | `set_*_pic_path`, `set_is_*_screenshot` | At once | `save_sys_config`, `save_screenshot_canshu` |
| Screenshot flags reset on SD unmount | (automatic, B2) | `set_is_*_screenshot` | Power-off | `save_sys_config` |
| Play mode (`PLAYCONFIG.PM`) | Play settings → Play mode | `set_play_mode` | Window close | `save_play_config` |
| Play mode (`PM`) | Now Playing button, toolbar, play menu | `set_play_mode` | Power-off | `save_play_config` |
| Resume (`RM`) | Play settings → Resume | `set_play_resume_mode` | Window close | `save_play_config` |
| Gapless (`GAP`) | Play settings → Gapless | `set_play_gap` | Window close | `save_play_config` |
| Max volume (`MAX_VOL`, `CUSTOM_VOL`) | Play settings → Max volume | `set_max_vol` (final value) | Window close | `save_play_config` |
| Boot volume on/off (`BOOT_VOL`) | Play settings → Boot volume, switch | `set_boot_vol` | Window close | `save_play_config` |
| Boot volume level (`CUSTOM_VOL`) | Play settings → Boot volume, slider | `set_custom_vol` | At once | `save_play_config` |
| Digital filter (`WAVE_FILTER`) | Play settings → Filter | `set_fliter_mode` | Window close | `save_play_config` |
| Balance (`BALANCE`) | Play settings → Balance | `play_config_set_channel_balance` | Window close | `save_play_config` |
| Folder jump (`PTF`) | Play settings → Folder jump | `set_through_dir` | Window close | `save_play_config` |
| Volume (`MEM_VOL`) | Volume keys, status bar volume slider | `set_virtual_vol` | Power-off | `save_play_config` |
| Bluetooth volume (`BT_VOL`) | Volume keys while on Bluetooth | `set_bt_virtual_vol` | Power-off | `save_play_config` |
| EQ on/off and preset (`EQ_CONFIG`) | Play settings → EQ | `set_eq_predetermined_config` | At once | `save_select_pre_deter_eq` |
| Custom EQ bands (`CUSTOM_GAIN`) | Play settings → EQ → Custom | `update_custom_gain` | At once | `save_custom_eq` |
| Bluetooth on/off (`BT_STATUS`) | Bluetooth switch | Bluetooth service | Power-off | `bluetooth_save_last_status` |
| Paired devices (`BT_PAIRED_DEVICES`) | Bluetooth pairing | `report_connected_device_action` | At once | `save_bt_paired_devices` |
| Favourites, play lists (`LIKE_SONG`, `LIST_SONG`) | Song menus | `add_to_like`, `add_song_to_list` | At once | direct SQL |
| Resume point (`MEMORY_PLAY`) | (automatic) | — | Power-off | `save_memory_play` |

Not reachable on the M3 Pro (no caller of their window, as found by N3), so not in the table: display direction, double click, hand-up display, screen wake-up, power supply, USB charge, S/PDIF, lock-screen dial, vehicle USB charge, the J3-style `sys_set_list.c`, `play_setting_list.c` and dialog setters.

So the owner is right: Auto update (N3) is only the worst case.
Every Play settings and System settings choice is lost by a forced stop while the user is still inside that menu, and the volume, the play mode changed on the Now Playing screen, the status bar brightness and the Bluetooth state are lost by any stop other than a normal power-off.

## Proposed fix

One central mechanism: autosave with a debounce, driven by the system timer and run on the UI thread.

- The system timer (`timer_cb` 0x469088, a timer-service thread, period 5000 ms set by `start_system_timer`) calls `get_fast_save_pow` (0x425d2c) on every tick, right after its factory / Bluetooth receiver mode return (`get_M5_Mode == 1`); that is its only caller (0x4690d4) and nothing else refers to it.
- N3b rewrites `get_fast_save_pow` in place: it posts `send_msg(0x186a7, n3b_autosave, 0)`, then returns `app_data->is_fast_save_pow` exactly as before.
`send_msg` is `SendNotifyMessage` to the main window, whose handler runs `wParam(lParam)` on the UI thread (0x421c44); the same timer already posts `screen_off_action` and `show_shutdown` this way.
- `n3b_autosave` (UI thread) returns at once unless `app_data->app_status == 0` (1 asleep, 2 USB/charging, 3 shutting down, 5 splash).
It hashes (h = h·33 + word) the volume, the Bluetooth volume, the Bluetooth state (`service+0x10`, what `bluetooth_get_source_status` reads), all 28 words of `sys_config` and all 16 words of `play_config`.
On the first run it takes the hash as "saved" (no save at boot).
When the hash differs from the saved one and equals the previous tick's hash (stable for one tick), it calls `save_config` and records the hash; if the Bluetooth value (`status != 1`, as `show_shutdown` computes it) differs from the last one saved, it also calls `bluetooth_save_last_status`.
- Result: any change of any of these settings, from any window, key or slider, reaches `song.db` 5–10 s after the last change, with one save per settled change.

### Why it is safe

- Thread: the save runs on the UI thread, like every stock save (`root_view_destroy`, `play_setting_win_destroy`, the vehicle-mode handler, `power_off`), so it cannot interleave with the power-off save, which also runs on the UI thread and ends by cutting the power.
- Shutdown and sleep: no save unless `app_status == 0`; every shutdown path that goes through `show_shutdown` sets 3 first (`timer_cb`, `comfirn_poweroff`, the long power key), and the low-battery path calls `power_off` directly on the UI thread, which never returns to the message loop.
- Database closed: `get_db` reopens it; the system timer starts after `InitDb`, `init_play_config` and `load_sys_conf` in `main`, so the pointers are valid.
- Concurrency with the library scanner thread: the same shared connection is already used by the scanner and by the UI saves in stock; SQLite is serialized.
- Cost and wear: one `UPDATE SYSCONFIG` (with `fsync`) and one `UPDATE PLAYCONFIG` per settled change, the same work a stock Play/System settings close does; holding a volume key or dragging a slider gives one save after it settles, not one per step.
The UI thread is woken once every 5 s for about 60 instructions (the screen-on path of the same timer already posts a message every 5 s).
- Transient values: anything that is in RAM for more than 5–10 s is persisted, where stock would persist it only at power-off.
This affects the stock quirk of leaving Bluetooth receiver mode (backlight level 5, lock screen on) and the e-book reader's temporary brightness (restored on pause); both are persisted by stock too if a power-off happens at that moment.

### Relation to N3

N3 saves Auto update at once; N3b would save it 5–10 s later anyway.
The byte ranges are independent and N3b does not change N3's bytes; the extra save of N3 is harmless (N3b then saves once more after the next tick).
m3pfix writes both byte sets with the one N3b switch.

## Patch

| Edit | Range | Kind |
| --- | --- | --- |
| `get_fast_save_pow` rewritten (18 words, 2 trailing `nop`) | 0x425d2c–0x425d73 (file 0x25d2c) | in place |
| `n3b_autosave` (70 words) | 0x682ba0–0x682cb7 (file 0x282ba0) | cave: tail of the dead `show_scroll_list_view_test` group 0x6820b0–0x682cb7, after F19 (0x682110–0x682947) and F20 (0x682960–0x682b8f) |
| State (data) | `.bss` page tail 0xb29a10–0xb29a1b (+0 hash saved, +4 previous hash, +8 Bluetooth value saved + 1) | free `.bss` from HANDOFF |

The generator checks that `get_fast_save_pow` has exactly one reference (the `jal` at 0x4690d4), that nothing outside the dead group branches into, addresses or points to 0x682ba0–0x682cb7, and that the edits overlap no range of any `research/work/*/patch.json`, `src/mods.c` or B11.
A separate check showed that F19's code (current `patch.json`) refers to nothing past its own range.
The emulation runs the timer side (`get_fast_save_pow`) and the UI side (`n3b_autosave`) together: baseline without save on the first tick; a change saved once it is stable; a held volume key gives one save; play mode, time mode, balance, UML, Bluetooth volume, first and last struct words; Bluetooth on/off adds `bluetooth_save_last_status(0/1)`; no save while `app_status` is 3 or 1, a save after it returns to 0; A→B→A gives no save; the return value of `get_fast_save_pow` and `$s0`/`$fp`/`$sp` are preserved.

MD5: stock `f52f17c351ec086b91154b490472d198`; stock + N3b `fd8979f63f5047195e9ac034dc0729c5`; stock + N3 + N3b `c10e6b1f036288c6f6e96a6839cf1444`.

Deliverables: `research/work/N3b/patch.json`, `research/work/N3b/scripts/gen_autosave.py` (run: `python -E -P research/work/N3b/scripts/gen_autosave.py firmware/rootfs/out/usr/project/bin/player research/work/N3/patch.json research/work/N3b/patch.json [out.bin]`), helpers `cu_map.py`, `cu_calls.py`, `plt.py` (real names of the PLT calls) in the same folder.

Listing of the changed code (from the generator):

```text
get_fast_save_pow 0x425d2c (new)
  addiu sp,sp,-0x18 ; sw ra,0x14(sp)
  lui a0,1 ; ori a0,a0,0x86a7          ; message 0x186a7
  lui a1,0x68 ; addiu a1,a1,0x2ba0     ; n3b_autosave
  jal send_msg ; move a2,zero
  lui v0,0xaf ; lw v0,0x10a0(v0)       ; app_data
  beqz v0,1f ; nop
  lw v0,0x84(v0)                       ; is_fast_save_pow
1:lw ra,0x14(sp) ; jr ra ; addiu sp,sp,0x18

n3b_autosave 0x682ba0
  frame (ra, s0)
  v0 = app_data ; if app_status != 0 -> out
  h = vol ; h = h*33 + bt_vol ; h = h*33 + *(0xaf4060)
  for w in sys_config[0..0x70) ; h = h*33 + w
  for w in play_config[0..0x40) ; h = h*33 + w
  h |= 1 ; s0 = 0xb29a10
  saved = s0[0] ; prev = s0[1] ; s0[1] = h
  if saved == 0 -> first (s0[0] = h, s0[2] = bt+1) -> out
  if h == saved or h != prev -> out
  jal save_config ; (delay) s0[0] = h
  a0 = (*(0xaf4060) != 1) ; if a0+1 != s0[2] { s0[2] = a0+1 ; jal bluetooth_save_last_status }
out: restore, return
```

The full before/after disassembly is printed by the generator.

## Proposed on-device tests

The owner runs every write and every stop; the agent only reads.

1. Install with m3pfix and check the player MD5 against the value m3pfix computes (stock + the owner's mods + N3b).
2. Pull `/data/userfs/song.db` to the PC and note `SYSCONFIG` and `PLAYCONFIG` (sqlite3).
3. For each kind of setting, change it, wait 15 s, then stop the player the way m3pfix does (`sync; kill -9 $(pidof player)`), let it restart (or reboot), and check the setting on the screen and in a fresh copy of `song.db`:
    - volume with the keys (screen on and screen off), `PLAYCONFIG.MEM_VOL`;
    - play mode with the Now Playing button, `PLAYCONFIG.PM`;
    - inside Play settings, Gapless and Balance without leaving the menu, `GAP`, `BALANCE`;
    - inside System settings, Backlight time and Power saving without leaving the menu, `LIGTH_ON_TIME`, `PS_TIME`;
    - status bar brightness, `LIGHT_LEVEL`;
    - Bluetooth on, then off, table `BT_STATUS`;
    - Auto update (N3 and N3b together), `UML`.
4. Negative test: change the volume and stop the player within 3 s; the old volume may come back (expected: the debounce needs 5–10 s).
5. Hold a volume key from minimum to maximum: `app.log` should show one `save_sys_config` / `sync file` block about 10 s after release, not one per step.
6. Normal power-off after a change still saves (stock path), and the player starts without an extra save (`app.log` has no save block in the first 10 s after boot).
7. Leave the player idle with the screen off for an hour and check that it still sleeps (no change in battery behaviour) and that `app.log` shows no saves while nothing changes.

## Open questions

- The resume point (`MEMORY_PLAY`) is still written only at a normal power-off; `save_memory_play` is a 30 KB function that drops and refills the table, so it was left out of N3b (it could be added to the same mechanism later, saving when the song changes).
- Whether the first-tick baseline should be replaced by a save at boot is a matter of taste; the current design never writes unless something changed.
- Not tested on the device (no device connected during this work); no `song.db` or `app.log` was pulled.
