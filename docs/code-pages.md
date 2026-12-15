# Code pages for old tags

| | |
| --- | --- |
| m3pfix controls | The "Language" page: the preset list "Code pages for your language" with "Use this preset" and "Factory setting", and the "Code page editor" with the pool "Available encodings", the 21-row "Fallback order", "Move up", "Move down" and "Undo my changes"; the factory reset on the Presets page also restores the factory table |
| Changes | In `/usr/project/bin/player`: the `charsets` table (504 bytes, VA 0xade538, file offset 0x6ce538) and, together with any non-factory table, a 4-byte code patch (VA 0x53a21c, file offset 0x13a21c) |
| Takes effect | After "Restart player": the write stops the player, which starts again only with the reboot |
| Undo | "Factory setting" (or "Factory reset (everything)") and "Write to player": the factory table and the factory code bytes are written back |
| Device status | Confirmed on the owner's device (2026-12-08) with the Central European table: ID3v2.3 and ID3v1 tags with CP1250 bytes, an ID3v2.4 UTF-8 tag and an ID3v2.3 Western Latin-1 tag all showed in the normal font |
| Sources | [`research/investigations/B11.md`](../research/investigations/B11.md), [`research/investigations/B11b.md`](../research/investigations/B11b.md), [`src/charsets.h`](../src/charsets.h), [`src/charsets.c`](../src/charsets.c), [`src/iconv_names.h`](../src/iconv_names.h), [`src/player_patch.c`](../src/player_patch.c) (`pp_apply`, `pp_connect`), [`tests/test_charsets.c`](../tests/test_charsets.c), [`research/tools/gen/gen_iconv_names.py`](../research/tools/gen/gen_iconv_names.py), [`research/tools/gen/make_tag_tests.py`](../research/tools/gen/make_tag_tests.py) |

This is not one of the fixed mods: it is a table the owner edits, plus a code patch that m3pfix switches on and off with it.
It is written with everything else by "Write to player" (see [How writing works](writing.md)).

## What changes for the user

Old song tags (ID3v1, and ID3v2 text frames saved as "ANSI"/ISO-8859-1) store letters as single bytes whose meaning depends on a code page.
Unicode tags (UTF-8 and UTF-16) carry their own meaning and are not affected by this tab.

Stock: the player decodes such old tags only with Chinese, Japanese and Korean code pages, and only when more than half of the bytes are non-ASCII.
A European title with a few accented letters is therefore passed on raw (and drawn with a tiny fallback font) or turned into Chinese characters.
For example, the byte `E9` (`é` in Latin-1) followed by an ASCII letter is a valid GBK pair and becomes one Chinese character.

With a regional table: the player tries the owner's code pages first and converts every old tag, so a made-up title "Éva – Dal" stored in CP1250 shows as written.
The price is that the top code page decides almost always: single-byte Windows code pages accept almost any byte sequence, so old Chinese, Japanese or Korean "ANSI" tags then show as European letters.

## How the stock player works

Tag text goes through `charsetConvert` (0x5399d4, `util.c`).
It is called during a media library update (`get_info` 0x4e5068, called from the scanner's `parserFile`), when a song starts playing (`print_media_info` 0x4b9348), and by the cue sheet parsers (`new_cue_parse`, `new_unicode_cue_parse`), `handle_file` and `read_normal`.

1. After handling hex-encoded UTF-16/GBK strings it calls `IsUtf8` (0x539098); a non-zero result copies the text as it is (log line `is utf 8 ---------`).
The stock `IsUtf8` rejects some valid UTF-8; that is fixed separately by [B11b](mods/B11b.md).
2. Otherwise it logs `ansi --------------` and counts, over the text, the non-ASCII bytes (`0x48($fp)`, starting from the length and decremented for every ASCII byte) and four families of lead bytes: `D0`/`D1` (`0x38($fp)`, Cyrillic), `CE`/`CF` (`0x3c($fp)`, Greek), `C3` (`0x40($fp)`) and `D8`/`D9`/`DB` (`0x44($fp)`, Arabic); a matched lead byte also skips the byte after it.
3. If the cue sheet flag is set (`get_cue_file_flag`), it calls `ansi2utf8` at once (0x53a1f4–0x53a20c).
4. Otherwise (0x53a21c–0x53a2c0) it calls `ansi2utf8` (0x53a2dc) only when the non-ASCII count is more than half of the length and each of the four family counts is below half of the non-ASCII count; in every other case the text is left as it is.

```text
53a1e4: jal   get_cue_file_flag
53a1e8: nop
53a1ec: beqz  $v0, 0x53a21c          ; not a cue sheet: the Chinese-text rules below
53a1f0: nop
53a1f4: ...                          ; cue sheet: ansi2utf8 at once
53a20c: jal   ansi2utf8
53a214: b     0x53a2e4
53a218: nop
53a21c: lw    $v1, 0x48($fp)         ; non-ASCII count
53a220: lw    $v0, 0x68($fp)         ; length
53a224: srl   $v0, $v0, 1
53a228: sltu  $v0, $v0, $v1
53a22c: beqz  $v0, 0x53a2e4          ; not more than half non-ASCII: leave it
...                                  ; four family tests, each may branch to 0x53a2e4
53a2c4: addiu $v1, $fp, 0x68         ; the ansi2utf8 call
53a2c8: addiu $v0, $fp, 0xa0
53a2cc: lw    $a0, 0x54($fp)
53a2d0: lw    $a1, 0x9c($fp)
53a2d4: move  $a2, $v1
53a2d8: move  $a3, $v0
53a2dc: jal   ansi2utf8
53a2e0: nop
53a2e4: ...                          ; common continuation
```

`ansi2utf8` (0x53a9f0) loops over the 21 slots of the table `charsets` (0xade538, slot address = 0xade538 + 24 × index, loop end `slti $v0, $v0, 0x15`).
For each slot it calls `utf8()` (0x5380d0) with the slot's name; if the whole input was converted it logs `charset <name>:<text>` and stops, otherwise it restores the lengths, clears the output and tries the next slot.
`utf8()` opens the converter with `iconv_open("UTF-8//TRANSLIT", name)` (0x538670), converts with `iconv` (0x5386ac) and closes it with `iconv_close` (0x5386b8).
It does not check the result of `iconv_open` for failure before using it (the three library calls go through the PLT and are mislabeled by `dis.py`; they are identified here by their arguments).
An unknown name therefore hands an invalid converter to `iconv`, which is expected to crash the player; m3pfix's sources treat this as fact, but it was not tried on the device.
If no slot converts the text, the raw bytes stay, which MiniGUI draws as missing or wrong glyphs.

The device's libiconv (GNU libiconv 1.15) knows the European code pages (CP1250, CP1252, ISO-8859-2 and many more), and the only font, Microsoft YaHei (`msyh.ttf`), covers U+00C0–U+00FF and all of U+0100–U+017F except U+0128, U+0129, U+012A, U+012C, U+012D and U+013B.
So the converter and the glyphs are there; only the table and the "more than half" rule stand in the way.

## The table

| | |
| --- | --- |
| Symbol | `charsets` (object, 504 bytes), in `.data` |
| VA | 0xade538–0xade72f |
| File offset | 0x6ce538–0x6ce72f (the data segment is loaded at VA = file offset + 0x410000; the code segment at file offset + 0x400000) |
| Layout | 21 slots of 24 bytes; each slot is a NUL-terminated name of at most 23 characters, the rest of the slot zero |
| References | Only `ansi2utf8` (0x53aa64, 0x53ab5c, 0x53ac50) |
| Factory bytes | MD5 `690edca44b46f0ad37f53937d173d98b` over the 504 bytes (checked by `tests/test_charsets.c`) |

The factory contents (`CS_FACTORY` in `src/charsets.c`, identical to the stock file):

| Slot | Name | Slot | Name | Slot | Name |
| --- | --- | --- | --- | --- | --- |
| 1 | GBK | 8 | HZ | 15 | EUC-KR |
| 2 | GB2312 | 9 | CP936 | 16 | CP949 |
| 3 | BIG5 | 10 | CP950 | 17 | ISO-2022-KR |
| 4 | EUC-CN | 11 | BIG5-HKSCS:2004 | 18 | JOHAB |
| 5 | ISO-2022-CN | 12 | BIG5-HKSCS:2001 | 19 | SHIFT_JIS |
| 6 | GB18030 | 13 | BIG5-HKSCS:1999 | 20 | SHIFT_JIS |
| 7 | BIG5-HKSCS | 14 | ISO-2022-CN-EXT | 21 | CP932 |

There is no Latin, Cyrillic, Greek or other European code page in it.
The separate `GBK` string at 0xa122a0, used by `gbk2utf8`, is not part of the table and is never changed.

## The "always convert" code patch

One instruction at the start of the "more than half" test is replaced by a branch to the `ansi2utf8` call that follows the tests:

| | VA | File offset | Bytes | Instruction |
| --- | --- | --- | --- | --- |
| Factory | 0x53a21c | 0x13a21c | `48 00 c3 8f` | `lw $v1, 0x48($fp)` |
| Patched | 0x53a21c | 0x13a21c | `29 00 00 10` | `b 0x53a2c4` |

```text
53a21c: b     0x53a2c4               ; patched: always go to the ansi2utf8 call
53a220: lw    $v0, 0x68($fp)         ; delay slot (stock instruction, unchanged)
...                                  ; 0x53a224-0x53a2c0: now skipped
53a2c4: addiu $v1, $fp, 0x68         ; ansi2utf8(text, out, &len, &outlen)
...
53a2dc: jal   ansi2utf8
```

The branch offset is (0x53a2c4 − 0x53a220) / 4 = 0x29.
The delay slot is the stock `lw $v0, 0x68($fp)`; it is harmless, because the call sequence at 0x53a2c4 sets `$v0` again before it uses it.
0x53a21c is reached only from the branch at 0x53a1ec, so the cue sheet path, which already called `ansi2utf8` unconditionally, is unchanged.
This is the path the cue sheet code already uses, so no new code is involved.

With the patch, every text that `IsUtf8` rejects goes through the table, pure ASCII included (without B11b the stock `IsUtf8` returns 0 for pure ASCII); every preset puts an ASCII-compatible code page on top, so ASCII comes out unchanged.

The code patch is tied to the table: m3pfix writes the patched bytes whenever the table differs from the factory bytes, and the factory bytes whenever the table is the factory table (`pp_apply` in `src/player_patch.c`).
The table alone, without the code patch, did not help on the device: European titles still failed the "more than half" test.

## Presets

"Use this preset" fills the table in the window; nothing is written until "Write to player".
A preset puts its own code pages on top in the given order and then fills the rest with the factory list, skipping names already present (case-insensitive) and the duplicate `SHIFT_JIS`; whatever does not fit falls off the end, and if fewer than 21 names remain, the last name is repeated (`cs_apply_preset`).

| Preset | On top | Languages (as shown in m3pfix) |
| --- | --- | --- |
| Factory setting (Chinese first) | — | As shipped by FiiO |
| Central European | CP1250, ISO-8859-2 | Hungarian, Polish, Czech, Slovak, Slovenian, Croatian, Bosnian, Serbian (Latin), Romanian, Albanian |
| Western European and Americas | CP1252, ISO-8859-15 | English, German, French, Spanish, Portuguese, Italian, Dutch, Danish, Norwegian, Swedish, Finnish, Icelandic, Catalan, Irish, Indonesian, Malay, Swahili |
| Cyrillic | CP1251, KOI8-R | Russian, Ukrainian, Belarusian, Bulgarian, Serbian (Cyrillic), Macedonian, Kazakh, Kyrgyz, Mongolian |
| Greek | CP1253, ISO-8859-7 | Greek |
| Turkish | CP1254, ISO-8859-9 | Turkish, Azerbaijani (Latin) |
| Baltic | CP1257, ISO-8859-13 | Estonian, Latvian, Lithuanian |
| Hebrew | CP1255, ISO-8859-8 | Hebrew, Yiddish |
| Arabic | CP1256, ISO-8859-6 | Arabic, Persian (Farsi), Urdu |
| Vietnamese | CP1258 | Vietnamese |
| Thai | CP874, TIS-620 | Thai |
| Japanese | CP932, SHIFT_JIS, EUC-JP | Japanese |
| Korean | CP949, EUC-KR, JOHAB | Korean |
| Chinese (Traditional) | CP950, BIG5, BIG5-HKSCS | Taiwan, Hong Kong, Macau |
| Chinese (Simplified) | GBK | Mainland China, Singapore |

Each regional preset puts exactly one Windows code page on top, because a single-byte Windows code page accepts almost every byte and therefore wins nearly always; the matching ISO-8859 code page comes second to catch the few bytes the Windows one leaves undefined.

For example, the Central European preset gives: CP1250, ISO-8859-2, GBK, GB2312, BIG5, EUC-CN, ISO-2022-CN, GB18030, BIG5-HKSCS, HZ, CP936, CP950, BIG5-HKSCS:2004, BIG5-HKSCS:2001, BIG5-HKSCS:1999, ISO-2022-CN-EXT, EUC-KR, CP949, ISO-2022-KR, JOHAB, SHIFT_JIS (CP932 falls off the end).

"Factory setting (Chinese first)" and "Chinese (Simplified)" give the factory table byte for byte: a preset whose own names only repeat the start of the factory list is filled with `cs_factory`.
So with either of them m3pfix reports "factory code pages" and writes the factory code back, the same as the "Factory setting" button.
`build.bat test` checks this (`tests/test_charsets.c`).
"Chinese (Traditional)" and "Korean" still end with CP932 twice; they are not meant to be the factory table.

## Ordering and validating names

The "Code page editor" shows two columns whose entries look the same: the name and a short description.
On the left is the pool of encodings ("Available encodings"), on the right the 21 numbered rows of the fallback order.
Dragging an encoding from the left onto a row replaces that row; the arrow beside an encoding puts it into the selected row.
Dragging a row on the right, or "Move up" and "Move down", changes the order; "Undo my changes" reloads the table read from the player.
The names themselves cannot be edited: a row can only get a name from the pool, a preset or a settings file.
A row that differs from the player has an orange mark.

A name is accepted only if all of these hold (`cs_name_valid`, `cs_validate`):

- it is 1 to 23 characters long (it must fit a 24-byte slot with its NUL);
- it consists only of letters, digits, `-`, `_`, `:` and `.`;
- it matches, case-insensitively, one of the 347 names in `src/iconv_names.h`, generated by `research/tools/gen/gen_iconv_names.py` from `iconv -l` on the M3 Pro (GNU libiconv 1.15, every alias included);
- no row is empty.

The character rule also keeps shell characters out of the second check.
Before every write, `pp_apply` asks the device's own libiconv about every name:

```sh
for n in 'CP1250' 'ISO-8859-2' ...; do
  LD_PRELOAD=/usr/lib/preloadable_libiconv.so iconv -f "$n" -t UTF-8 </dev/null >/dev/null 2>&1 || echo "BAD:$n"
done
```

Any `BAD:` stops the write, and nothing is changed.
"Load my settings" and "Apply my settings" check the `codepages=` line of the settings file in the same way (21 entries, each a valid name) before it fills the table.

A name that differs from the factory name only in case (for example `gbk`) is valid for libiconv, but the table bytes then differ from the factory bytes, so m3pfix treats the table as modified and writes the code patch.

## What is written

`pp_apply` builds the wanted file from the file read from the player:

1. `cs_to_bytes` writes the 21 names into the 504 bytes at file offset 0x6ce538, each slot zero-filled after its name.
2. If the table is byte-identical to the factory table, the 4 bytes at file offset 0x13a21c get the factory bytes `48 00 c3 8f`; otherwise the patched bytes `29 00 00 10`.
3. The mods, home order and touch limits follow (see [How writing works](writing.md)).

Only the bytes that differ from the player are written.
Changing a few rows writes only those slots (ranges closer than 16 bytes are merged); switching between the factory and a custom table also writes the 4 code bytes.

## How m3pfix reads it

When the player is read (`pp_connect`):

- the table and the code bytes are part of the masked regions, so any table and either code state are accepted as FW1.1.1 (`PLAYER_MD5_MASKED`);
- the code bytes must be either the factory or the patched bytes, otherwise the file is refused;
- the table is decoded by `cs_from_bytes`, which requires every slot to hold a non-empty name of printable ASCII (0x21–0x7e) ended by a NUL within the slot.
If that fails, the log says the table is damaged, the window starts from the factory table, and writing it repairs the table;
- the status line shows "FW1.1.1, factory code pages" when the table is byte-identical to the factory table, and "FW1.1.1, modified code pages" otherwise.

The code state is not shown separately; it is recomputed from the table at the next write, so a factory table with the patched code bytes (not something m3pfix writes) would be set back to the factory code bytes then.

## How factory is restored

- "Factory setting" on this tab (`cs_factory`) fills the window with the 21 factory names; "Write to player" then writes the factory table and the factory code bytes `48 00 c3 8f`.
- "Factory reset (everything)" on the fixes tab does the same together with the mods, the touch limits and the home order, and opens the write confirmation at once.
- If m3pfix first read an unmodified player, its saved copy `m3pfix-data\backups\player-f52f17c351ec086b91154b490472d198.bin` is the factory file; the official update `M3Pro.zip` also restores the whole system.

## Interactions and risks

- The top code page decides nearly always.
With a European preset, old Chinese, Japanese or Korean "ANSI" tags are shown as European letters; Unicode tags are not affected.
- Latin-1 text under the Central European table: letters that differ between ISO-8859-1/CP1252 and CP1250 change (the device test showed a Latin-1 `ñ` as `ń`, as expected).
- Valid UTF-8 that the stock `IsUtf8` rejects is converted a second time and garbled (`Ö` becomes `Ă–` under CP1250).
This existed before (such text went to the Chinese code pages or stayed raw), but a European table makes it visible; tick [B11b](mods/B11b.md) ("Recognise UTF-8 tags") with any non-factory table.
- Library lists show the text stored in `song.db` by the last media library update (`get_info` runs in the scanner), while the playing screen decodes again when a song starts (`print_media_info`).
After changing the table, run Settings → Update media library → Update now; whether an update rewrites the stored text of files that have not changed was not verified.
- A hand-made table with a 7-bit encoding (HZ, ISO-2022-*) or SHIFT_JIS on top could change some ASCII characters of old tags; no preset does this, and this was not tested.
- An invalid name would make the player crash when it decodes a tag; m3pfix's two checks (built-in list and the device's own `iconv`) prevent writing one.
- No overlap with the mods: the table is in `.data` (0xade538–0xade72f) and the code patch is one word at 0x53a21c, which no mod touches.
B11b changes `IsUtf8` (0x539098–0x539167), which runs before this code.

## How to verify on the device

1. Pick the preset for your language, "Use this preset", "Write to player", then "Restart player".
2. Make test files with `research/tools/gen/make_tag_tests.py` (ID3v2.3 with CP1250 bytes, ID3v1 with CP1250 bytes, ID3v2.4 UTF-8, ID3v2.3 Latin-1), copy them to the card and update the media library.
3. Play each file: the titles show the accented letters in the normal font.
4. In `/data/userfs/app.log` an old-style tag shows `ansi --------------` followed by `charset CP1250:<title>` (for the Central European preset); a UTF-8 tag shows `is utf 8 ---------`.
5. m3pfix: "Read player" reports "FW1.1.1, modified code pages"; after "Factory setting", "Write to player" and "Restart player" it reports "factory code pages" again, and the 4 bytes at file offset 0x13a21c read `48 00 c3 8f`.
