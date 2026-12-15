# Home screen arrangement (F3, F12)

| | |
| --- | --- |
| m3pfix control | Group "Home screen (drag icons to any place)" (fixes tab): the 2 × 4 grid as on the player, "Hide" buttons, the list of hidden icons, "Factory order" |
| Kind | Setting (the item shown in each of the 8 slots); not touched by the "Recommended" and "Bug fixes only" presets; "Factory reset (everything)" and "Factory order" set the factory order |
| Changes | Data only: up to 24 words (96 bytes) in three jump tables of `/usr/project/bin/player`, plus a 20-byte title stub over a dead function while at least one slot is empty |
| Takes effect | After "Restart player": the write stops the player, which starts again only with the reboot |
| Undo | "Factory order" and "Write to player": the factory tables are written back, and the stub is replaced by the factory bytes |
| Device status | F3: the owner uses a changed order with empty slots at the end on the device (title stub installed). F12: an order with an empty slot between icons is built and checked offline, not yet written to the device |
| Sources | [`research/investigations/F3.md`](../research/investigations/F3.md), [`research/investigations/F12.md`](../research/investigations/F12.md), [`research/work/F3/layout.json`](../research/work/F3/layout.json), [`research/work/F3/scripts/apply_check.py`](../research/work/F3/scripts/apply_check.py), [`src/mods.c`](../src/mods.c) (`home_read`, `home_write`, `home_valid`), [`src/main.c`](../src/main.c) (the editor) |

## What changes for the user

The home screen of the M3 Pro is a grid of 8 icons, 2 per row and 4 rows.
In the factory player the order is fixed: Library, Now playing / File browser, Recorder / Settings, E-book / Calculator, Gallery.

With m3pfix the owner can put any icon in any slot, and can hide icons.
A hidden icon leaves an empty slot: a blank tile with no picture and no title, and a tap on it does nothing.
The other icons keep their places; empty slots can be anywhere in the grid (F12), not only at the end.
Settings can be moved but never hidden, because it is the way to About and to the 10-tap ADB trick.

Each icon keeps its picture, its title in the current language and its action; only its place changes.

## How the stock player works

- The home screen is `show_action` (0x5abcd8, `m5_main_win.c`), shown by `show_m5_home_win`.
It is rebuilt by `show_action` every time it is shown.
- `show_action` creates a `RelativeLayout` and calls `create_main_win_item` (0x5ad3a0) eight times.
Each call stores an item id in the view field `+0x84`, 1 to 8 in creation order, and places the item relative to an earlier one.
The result is the 2-column, 4-row grid, row by row: slot 1 top left, slot 2 top right, and so on to slot 8 bottom right.
The id is therefore the slot number.
- What a slot shows and does is selected by the id in three `switch` statements, each compiled as a 9-entry jump table (index 0 is the switch default; `sltiu id, 9` bounds check):

| Table | VA | File offset | Reader | Dispatch | Entry points to |
| --- | --- | --- | --- | --- | --- |
| icon | 0xa17d40 | 0x617d40 | `main_item_draw` (0x5ad4d4) | table address loaded at 0x5ad580, `jr` at 0x5ad58c | a block calling `get_theme_home_*` and `load_bmp` |
| click | 0xa17d6c | 0x617d6c | `main_item_click` (0x5adac4) | 0x5adafc, `jr` at 0x5adb08 | a block calling the item's `show_*` function |
| title | 0xa17e2c | 0x617e2c | `main_item_get_name` (0x5adef8) | 0x5adf2c, `jr` at 0x5adf38 | a block calling `get_text("home", key)` |

- Each table is 9 little-endian 32-bit code addresses, 36 bytes, at address = table VA + 4 × id.
Each table has exactly one code reference (its reader), the target addresses are stored nowhere else in the file, and the executable is non-PIC with no relocation on the tables.
- Factory table contents (the stock item of each id):

| Id | Slot | Icon entry | Click entry | Title entry | Item (m3pfix name, `show_*` function, text key) |
| --- | --- | --- | --- | --- | --- |
| 0 | none (switch default) | 0x5ad6b4 | 0x5adc54 | 0x5ae060 | nothing |
| 1 | row 1, left | 0x5ad624 | 0x5adbb4 | 0x5adf40 | Library (`show_cate_main_win`, `category`) |
| 2 | row 1, right | 0x5ad594 | 0x5adb10 | 0x5adf64 | Now playing (`show_new_playing_win`, `playing`) |
| 3 | row 2, left | 0x5ad5b8 | 0x5adb7c | 0x5adfac | File browser (`show_file_browser_win`, `browser_file`) |
| 4 | row 2, right | 0x5ad600 | 0x5adba4 | 0x5adfd0 | Recorder (`show_recorder_win`, `recorder`) |
| 5 | row 3, left | 0x5ad5dc | 0x5adb94 | 0x5adf88 | Settings (`show_settings`, `settings`) |
| 6 | row 3, right | 0x5ad648 | 0x5adbc4 | 0x5adff4 | E-book (`show_ebook_*`, `ebook`) |
| 7 | row 4, left | 0x5ad66c | 0x5adc10 | 0x5ae018 | Calculator (`show_calculator_win`, `calculator`) |
| 8 | row 4, right | 0x5ad690 | 0x5adc20 | 0x5ae03c | Gallery (`show_pictures_list_win`, `picture`) |

- Everything tied to the position stays with the slot id: the column alignment of icon and text (`id & 1` in `main_item_draw`), the per-slot layout margins (`+0xec`) and the relative-layout anchors.
So permuting the table entries moves the items and keeps the layout correct; changing the ids in `show_action` instead would break the column alignment.
- Icons are resolved by file name (`res/theme/theme1/home/btn_home_*.png`) and centred from the bitmap width, so any icon fits any slot.
No other code reads the ids or the tables (no focus index, no key handler, no saved position; see the F3 investigation for the full search).

### The default entries, used for empty slots

- Icon default (0x5ad6b4): the bitmap structure on the stack is zeroed and no picture is loaded; MiniGUI 3.2's `_begin_fill_bitmap` returns early for a zero width, height or bits pointer, so nothing is drawn.
- Click default (0x5adc54): `return 1`; the tap is consumed and does nothing.
- Title default (0x5ae060): it returns the result variable, which `main_item_get_name` initialises to 0, so the title would be NULL.
`main_item_draw` passes the title to `get_draw_text_size`, which was not shown to accept NULL; so an empty slot does not use the title default but the stub below.

### The title stub

While at least one slot is empty, m3pfix writes 20 bytes over the start of `test_enter_usb_disk_mode` (VA 0x530b28, file offset 0x130b28).
That function has no callers and no stored pointer to it.
The empty slot's title entry points to the stub, which runs inside the frame of `main_item_get_name`:

```text
530b28: lui   $v0, 0xa1
530b2c: addiu $v0, $v0, 0x1899   ; 0xa11899: the NUL that ends the stock string "mass_storage\n", i.e. ""
530b30: sw    $v0, 0x18($fp)     ; main_item_get_name's result variable
530b34: j     0x5ae064           ; main_item_get_name's common exit (lw $v0, 0x18($fp); return)
530b38: nop
```

Factory bytes of these 20 bytes: `d8ffbd27 2400bfaf 2000beaf 21f0a003 1800c0af` (`addiu sp, sp, -0x28; sw ra, 0x24(sp); sw fp, 0x20(sp); move fp, sp; sw zero, 0x18(fp)`).
New bytes: `a100023c 99184224 1800c2af 19b81608 00000000`.
The rest of `test_enter_usb_disk_mode` is used by other mods (F7, B8b, B4) from 0x530b40 on; the stub range 0x530b28–0x530b3b does not overlap them.
No branch or jump in `.text` targets 0x530b2c–0x530b3b.

## What m3pfix writes

An order is 8 numbers, one per slot (slot 1 top left to slot 8 bottom right): the factory id of the item shown there (1 to 8), or 0 for an empty slot.
The factory order is `1 2 3 4 5 6 7 8`.

`home_write` (in `src/mods.c`) writes, for every slot `s` from 1 to 8:

- icon table entry `s` (VA 0xa17d40 + 4s) = factory icon entry of the item;
- click table entry `s` (VA 0xa17d6c + 4s) = factory click entry of the item;
- title table entry `s` (VA 0xa17e2c + 4s) = factory title entry of the item, or 0x530b28 (the stub) for an empty slot.

For an empty slot the icon and click entries are the factory default entries (0x5ad6b4 and 0x5adc54).
Entry 0 of each table is never written.
Then the 20 stub bytes at 0x530b28 are set to the stub if any slot is empty, and to the factory bytes otherwise.
All three tables and the stub are rewritten every time; the write itself then changes only the bytes that differ from the device.

### Example: File browser first (F3)

Order `3 1 2 4 5 6 7 8`: File browser, Library / Now playing, Recorder / Settings, E-book / Calculator, Gallery.
Only slots 1 to 3 change; 9 words, 11 bytes differ from stock.

| VA (file offset) | Table, slot | Before | After |
| --- | --- | --- | --- |
| 0xa17d44 (0x617d44) | icon, 1 | 0x5ad624 (Library) | 0x5ad5b8 (File browser) |
| 0xa17d48 (0x617d48) | icon, 2 | 0x5ad594 (Now playing) | 0x5ad624 (Library) |
| 0xa17d4c (0x617d4c) | icon, 3 | 0x5ad5b8 (File browser) | 0x5ad594 (Now playing) |
| 0xa17d70 (0x617d70) | click, 1 | 0x5adbb4 | 0x5adb7c |
| 0xa17d74 (0x617d74) | click, 2 | 0x5adb10 | 0x5adbb4 |
| 0xa17d78 (0x617d78) | click, 3 | 0x5adb7c | 0x5adb10 |
| 0xa17e30 (0x617e30) | title, 1 | 0x5adf40 | 0x5adfac |
| 0xa17e34 (0x617e34) | title, 2 | 0x5adf64 | 0x5adf40 |
| 0xa17e38 (0x617e38) | title, 3 | 0x5adfac | 0x5adf64 |

The words are stored little-endian, for example 0x5ad5b8 as `b8 d5 5a 00`.
The stock player with this order has MD5 `26e825056d0b8bf657b708052c3e3a5a` (stock `f52f17c351ec086b91154b490472d198`); `tests/test_mods.c` checks it.

### Example: empty slots between icons (F12)

Order `2 0 0 3 5 0 7 0`: Now playing, empty / empty, File browser / Settings, empty / Calculator, empty.
The three tables then hold (entry 0 first, unchanged):

```text
icon  0x5ad6b4 0x5ad594 0x5ad6b4 0x5ad6b4 0x5ad5b8 0x5ad5dc 0x5ad6b4 0x5ad66c 0x5ad6b4
click 0x5adc54 0x5adb10 0x5adc54 0x5adc54 0x5adb7c 0x5adb94 0x5adc54 0x5adc10 0x5adc54
title 0x5ae060 0x5adf64 0x530b28 0x530b28 0x5adfac 0x5adf88 0x530b28 0x5ae018 0x530b28
```

and the stub is written at 0x530b28.
`tests/test_mods.c` checks that this order is accepted, written and read back; the stock player with this order has MD5 `fb599498d3033577261c9834f59752c8` (computed for this page with a re-implementation of `home_write`, not checked by the tests).

### The rules (`home_valid`)

- Each value is 0 to 8.
- Each item id 1 to 8 appears at most once; 0 (empty) may appear any number of times, in any slot (F12; before F12 m3pfix allowed empty slots only at the end, a choice of m3pfix, not a limit of the player).
- Settings (id 5) must be present.
- An order that breaks a rule is refused before anything is written ("the home screen order is not valid").

## How m3pfix reads the order back

`home_read` decodes the order from the player file:

1. Entry 0 of each table must hold its factory value.
2. The 20 stub bytes must be either the stub or the factory bytes.
3. For each slot, the click table entry tells the item: it must equal the factory click entry of exactly one id 0 to 8.
4. The icon entry of the slot must be the factory icon entry of the same id, and the title entry the factory title entry of that id (or the stub address for id 0).
5. If any slot is empty, the stub must be installed.
6. The decoded order must pass `home_valid`.

If any step fails, the player is not recognised and m3pfix writes nothing (see [How writing works](writing.md)).
The 24 table words of slots 1 to 8 and the 20 stub bytes are part of the regions that are zeroed for the firmware identity check (`mask_patch_regions`), so any order m3pfix wrote still identifies FW1.1.1; entry 0 of each table is not masked and must stay factory.
The order is also saved and loaded with the other settings ("Save my settings"; see [Presets and settings](presets-and-settings.md)).
The console tool `test_apply` sets it with `test_apply home <8 ids separated by commas>`, for example `test_apply home 3,1,2,4,5,6,7,8`; `test_apply home 1,2,3,4,5,6,7,8` restores the factory order.

## The editor in m3pfix

- The grid shows the 8 slots exactly as on the player, two per row; an empty slot shows "empty".
- Each icon has a "Hide" button; Settings shows "always" instead.
"Hide" empties the slot in place; the other icons do not move.
- Dragging an icon onto another slot swaps the two; onto an empty slot it moves there and leaves its old slot empty.
Settings can be dragged like any other icon.
- Hidden icons are listed under the grid.
A hidden icon can be dragged onto any slot except the one holding Settings: it takes that slot, and the icon that was there becomes hidden.
Dropping it on Settings is refused with the log message "Settings always stays on the home screen".
A click on a hidden icon (press and release on it) puts it in the first empty slot; if there is none, the log says so.
- A slot that differs from the order on the player has an orange bar at its left.
- "Factory order" sets `1 2 3 4 5 6 7 8`.
- Editing is disabled while m3pfix is busy or a confirmation dialog is open.
- Nothing is written until "Write to player".

## Interactions and risks

- The three tables are always written together from the same order, so icon, title and action cannot disagree.
- The click behaviour moves with the item, including its special cases: Now playing opens the song list when the play status is 3 or 8; E-book and Gallery show a scan window on first use.
- Empty slots: the blank, inert tile relies on MiniGUI skipping a zero-size bitmap and on the title stub.
Empty slots at the end are in use on the owner's device; a gap between icons is not yet tested on the device, although nothing in the player depends on where an empty slot is (the tables are indexed by slot and each slot is drawn on its own).
- The stub occupies the first 20 bytes of `test_enter_usb_disk_mode`, which is otherwise used as a code cave by F7, B8b and B4 from 0x530b40; any new mod must not take 0x530b28–0x530b3b.
- Hiding Settings is impossible by design: without it the About page and the 10-tap ADB trick would be out of reach from the player.
- The number of slots (8) and the grid shape are fixed by `show_action`; changing them needs code changes and is out of scope.
- No overlap with other m3pfix patch regions.

## How to verify on the device

1. Read the player in m3pfix: the log line "Home screen order: factory" or "changed" shows the state, and the grid shows the order on the player.
2. Arrange the grid, "Write to player", then "Restart player".
3. On the home screen check, row by row, that each slot shows the expected icon and title, and that each icon opens the matching window (Now playing both while a song plays and while stopped).
4. Check the alignment of icon and text in both columns, and in a second language (a language change redraws the titles).
5. An empty slot must be blank (no picture, no title) and a tap on it must do nothing.
6. For F12: write an order with a gap, for example `2,0,3,4,5,0,7,0` with `test_apply` or the same arrangement in the editor, and check that the empty tiles are blank and inert and that the other tiles keep their places and actions.
7. Return to the home screen from several places (back key long press, after USB disconnect, after the power-key wake) and check that the order stays.
8. Read the player again: the grid must show the order just written.

## Undo

Press "Factory order" (or "Factory reset (everything)", which also resets the other changes) and "Write to player".
The factory entries of all three tables are written back, and because no slot is empty the factory bytes of `test_enter_usb_disk_mode` are restored too; the file then holds exactly the factory bytes in these regions (`tests/test_mods.c` checks this).
