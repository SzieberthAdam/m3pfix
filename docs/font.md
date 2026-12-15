# Player font (F13)

| | |
| --- | --- |
| m3pfix switch | Drop a `.ttf` or `.otf` onto the window, then "Install" in the dialog (`font_stage`, `font_install`); "Factory reset" in the "Player font" box (always offered once the player is read) (`font_factory`) |
| Changes | `/etc/MiniGUI.cfg` (the `fontfile0=` line), `/data/m3pfix_font.ttf`, `/data/m3pfix_font.ttf.md5`, `/data/m3pfix_font.boots`, once `/data/m3pfix_MiniGUI.cfg.orig`; refreshes `/etc/init.d/S89m3pfix_adb` |
| Needs | Permanent ADB (its boot script holds the font guard) |
| Takes effect | m3pfix reboots the player itself after the install and after "Factory reset" |
| Undo | "Factory reset"; also automatic through the font guard if the player does not come up |
| Device status | Built and checked on the PC; not yet installed on a device |
| Sources | [`src/font.c`](../src/font.c), [`research/investigations/F13.md`](../research/investigations/F13.md), [Permanent ADB](permanent-adb.md) |

## How the stock player gets its font

The player is a MiniGUI 3.2 program.
MiniGUI reads `/etc/MiniGUI.cfg` once, at start.
Its `[truetypefonts]` section declares one font:

```ini
[truetypefonts]
font_number=1
name0=ttf-msyh-rrncnn-0-0-UTF-8
fontfile0=/usr/share/minigui/res/font/msyh.ttf
```

`msyh.ttf` is Microsoft YaHei, 28.9 MB, with Latin, Cyrillic, Greek and Chinese/Japanese (no Korean Hangul in the sampled characters).
The player creates its logical fonts with the family name `msyh` (strings at 0x612524 and 0x618240 of the player), so m3pfix keeps `name0` and changes only `fontfile0`.
MiniGUI renders with FreeType 2 (`freetype2.c`, `FT_New_Face` in `libminigui_ths-3.2.so`), which reads TrueType (`glyf`) and CFF-based OpenType outlines.

Space: the root filesystem is 92 % full (about 5 MB free), the data partition `/data` (UBIFS) has about 12.5 MB free, so the custom font lives on `/data` and the factory font file is never touched.

## The check on the PC

`font_check` reads the dropped file and refuses it unless:

- the sfnt version is TrueType (`00 01 00 00` or `true`) or OpenType (`OTTO`); a collection (`ttcf`, `.ttc`) is refused;
- the tables `cmap`, `head`, `hhea`, `hmtx` and `maxp` exist, and `glyf` or `CFF ` (outlines);
- there is a Unicode `cmap` subtable (platform 0, or platform 3 encoding 1 or 10) in format 12 or format 4;
- every printable ASCII character (U+0021–U+007E) has a glyph.

It then counts what the font covers, through its own `cmap` lookup (formats 4 and 12):

| Set | Characters | Count |
| --- | --- | --- |
| Accented Latin | Hungarian, German, French, Spanish, Polish and Czech letters, upper and lower case | 70 |
| Cyrillic | А–я, Ё, ё | 66 |
| Greek | Α–Ω, α–ω (without the final sigma and the unused U+03A2) | 48 |
| Chinese/Japanese/Korean | 16 common Chinese characters, 8 kana, 6 Hangul syllables | 30 |

The font's full name comes from its `name` table (name id 4, Windows or Macintosh platform).
The dialog shows the name, the size and the four counts, and says that letters the font lacks are drawn empty.

Checked on Windows fonts: Arial, Segoe UI and Consolas cover the three alphabets fully and none of the CJK sample; the factory YaHei covers all but the Korean sample; `msyh.ttc` and a non-font are refused.

A checked font is kept as `m3pfix-data\font\pending.ttf` until it is installed.

## Install

`font_install`:

1. Needs a connected player with permanent ADB; otherwise it stops with an explanation.
2. Rewrites the boot script (`pp_set_permanent_adb(true)`), so the device has the current font guard.
3. On the device, in one command:
   - saves `/etc/MiniGUI.cfg` once as `/data/m3pfix_MiniGUI.cfg.orig` (never overwritten later);
   - points `fontfile0` at the factory font (`sed -i 's|^fontfile0=.*|fontfile0=/usr/share/minigui/res/font/msyh.ttf|' /etc/MiniGUI.cfg`);
   - deletes an older custom font and its side files;
   - reads the free space of `/data` (`df -k /data`).
   At this point the device is on the factory font, so no later failure can leave the configuration pointing at a missing file.
4. Refuses if the font would leave less than 2 MB free on `/data`.
5. Pushes the font to `/data/m3pfix_font.ttf.new`.
6. On the device: checks its MD5, renames it to `/data/m3pfix_font.ttf`, writes the MD5 to `/data/m3pfix_font.ttf.md5`, writes `0` to `/data/m3pfix_font.boots` (the trial counter), syncs, points `fontfile0` at `/data/m3pfix_font.ttf`, syncs, and checks the line.
If any step fails, it points `fontfile0` back at the factory font and deletes the custom files.
7. Reboots the player (`sync; reboot`).

## The trial and the font guard

A new font is "on trial" until the player has run on it for one minute.
The [boot script](permanent-adb.md) protects the trial:

- before the player starts, a missing or damaged font file (MD5 mismatch) puts the factory font back;
- each boot on trial increments `/data/m3pfix_font.boots`; at the fourth boot the factory font comes back;
- the crash keeper counts player restarts; at the third restart in one boot on trial the factory font comes back (the next start of the player uses it);
- after one minute with the same player process, the crash keeper deletes `/data/m3pfix_font.boots`: the font is proven, and later crashes no longer touch it.

"Read player" shows the state in the "Player font" box: factory, custom on trial, or custom.

## Factory reset

The button is shown whether the player is on the factory or a custom font: it also repairs a configuration that points at a missing or broken font.

`font_factory` points `fontfile0` back at `/usr/share/minigui/res/font/msyh.ttf`, deletes `/data/m3pfix_font.ttf`, its `.md5`, `.new` and the trial file, syncs, checks the line and reboots.
It does not need permanent ADB.

## Risks

- Letters the font lacks are drawn empty everywhere: song titles, file names, and the menus of languages the font does not cover.
The dialog shows the coverage before anything is written.
- A font FreeType accepts on the PC but MiniGUI cannot use would leave the player without a working screen; the guard puts the factory font back at the third player restart or the fourth boot, and ADB stays available through the boot script.
- Large fonts load more slowly and use more memory; the M3 Pro has 58 MB of RAM.
- `/etc/MiniGUI.cfg` is on the root filesystem; m3pfix changes only the `fontfile0=` line, and the original is kept on `/data`.

## How to verify on the device

1. Turn permanent ADB on, drop a Latin/Cyrillic font (for example a free sans-serif) onto m3pfix, install.
2. After the reboot: menus and song titles use the new font; "Read player" shows "custom (not yet proven: on trial)" during the first minute and "custom" afterwards.
3. "Factory reset": the stock font is back.
4. Guard test (optional): with a custom font on trial, replace `/data/m3pfix_font.ttf` with a broken file over ADB and reboot; the player must come up with the factory font.
