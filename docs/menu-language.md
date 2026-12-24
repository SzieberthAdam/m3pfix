# Menu language

| | |
| --- | --- |
| m3pfix switch | "Player language" on the Language page: click the circle of a row, then "Set on the player" and confirm (`slots_set`, job `JOB_LANG_SLOTS`) |
| Reads | At every "Read player": the stored language (`lang_read`, read-only); the log says "Menu language: ..." |
| Writes | The one row of the `LANGUAGE` table in `/data/userfs/song.db`, and the file change counter in its header |
| Takes effect | m3pfix restarts the player; it starts in the new language |
| Undo | Pick the old language and set it again; or the player's own `Settings → System settings → Language/语言` |
| Sources | [`src/language.c`](../src/language.c), [`tests/test_language.c`](../tests/test_language.c) |

## Where the player keeps it

The player keeps most settings in the SQLite database `/data/userfs/song.db`.
The menu language is the single INT row of the table `LANGUAGE (language INT)`; the player reads it at start-up (`init_language.c`) and writes it when the language is changed in its own menu.
The value indexes the player's list of language folders in `/usr/project/res/language` (from the string table next to `language_win.c` in the player):

| Value | Folder | Language |
| --- | --- | --- |
| 0 | `zh_CN` | Chinese (Simplified) |
| 1 | `zh_TW` | Chinese (Traditional) |
| 2 | `en` | English |
| 3 | `fr` | French |
| 4 | `de` | German |
| 5 | `ja` | Japanese |
| 6 | `ko` | Korean |
| 7 | `ru` | Russian |
| 8 | `es` | Spanish |
| 9 | `th` | Thai |
| 10 | `it` | Italian |

The player's own menu lists them in a different order (Chinese, English, Japanese, Korean, French, German, Spanish, Thai, Russian, Italian); m3pfix shows that order.
The folders `cz` and `po` exist but are not in the list.
`SYSCONFIG.LANGUAGE` is a different column (0 on the owner's player, which is in English) and is not used for the menu language.

Seen on the owner's player (2026-12-10): `LANGUAGE.language = 2`, menus in English.

## How m3pfix writes it

The player has no `sqlite3` program, so m3pfix reads and rewrites the page itself:

1. Checks that `song.db` exists, that no rollback journal or WAL file is next to it (a half-finished write of the player) and that the language folder exists.
2. Stops the player the same way as [the program writer](writing.md) (SIGTERM, then SIGKILL after a sync); stopped like that it saves nothing, so it cannot write the old language back.
3. Copies page 1 and the `LANGUAGE` table's page to the PC with `dd` (page size from the file header, 4096 on the player).
4. Finds the table's root page in `sqlite_master`: on page 1, and once the schema has grown past one page (page 1 is then an interior page of the schema's b-tree, as on the owner's player since December 2026), on the pages under it, which it copies one by one.
   It checks that the table is one leaf page with one row, and builds the page again with that row: payload 3 bytes, the old rowid, record header `[2, 1]` (one 8-bit integer), the value.
   The rest of the usable page is zeroed.
   In page 1 it adds one to the file change counter (offset 24) and sets "version valid for" (offset 92) to the same number.
5. Uploads each page to `/tmp`, checks its MD5, writes it in place with `dd ... conv=notrunc`, syncs and checks the MD5 of the page read back from `song.db`.
6. Reads the language again and compares it, then restarts the player (it restarts also when a step failed, because the player was stopped).

## Tests

- `tests/test_language.c` applies the same change to a copy of `song.db` on the PC.
  On a copy of the owner's database the result passed SQLite's `PRAGMA integrity_check` for the values 0, 1, 5, 10, also after SQLite itself had stored 0 or 1 (which it writes in a shorter form), and the 796 songs were unchanged.
  On a later copy whose schema spans several pages (21 schema entries; page 1 an interior page) and on a test database with a 1024-byte page and 91 tables, the change passed `PRAGMA integrity_check` too.
- Reading the language from the player (read-only) returned 2 = English, matching its menus.

## The language list (F23)

The player has exactly 11 language places, the values above, and the program cannot have more: a value without a folder makes `load_lng_res` build its path from NULL, and the player crashes at start (emulated; [F23](../research/investigations/F23.md)).
So a language the player does not have, such as Hungarian, goes into one of the 11 places instead, and m3pfix changes no byte of the player program for it.

On the Language page, the card "Player language" works like the code page editor: the languages that can move are on the left, the 11 places on the right; the circle of a place marks the language the player starts in.
Drag a language onto a place, or select a place and click the language's arrow, to put it there; the language it replaces leaves the list, and one already in another place swaps with it.
Drag a place, or use "Move up" and "Move down", to change the order; the top movable place cannot go up and the bottom one cannot go down.
"Set on the player" writes the list and the chosen language together (after a confirmation; one stop and restart of the player), "Factory list" prepares the factory list.

| Places | Language | Why |
| --- | --- | --- |
| 1, 2 (values 0, 1) | Chinese (Simplified), Chinese (Traditional), fixed | The player gives these values the Chinese date layout of the clock faces and the Chinese guide pictures |
| 3 (value 2) | English, fixed | English always stays in the list |
| 6, 7 (values 5, 6) | Japanese, Korean, fixed | A dialog of the player lays these values out for CJK text |
| 4, 5, 8–11 (values 3, 4, 7–10) | Any six of the movable languages, in any order | No special behaviour |

The movable languages: FiiO's French, German, Russian, Spanish, Thai and Italian, and 28 that m3pfix brings (`resources/m3pfix-player-<code>.txt`, built into m3pfix): Albanian, Belarusian, Bulgarian, Catalan, Croatian, Czech, Danish, Dutch, Estonian, Finnish, Galician, Greek, Hungarian, Icelandic, Indonesian, Latvian, Lithuanian, Macedonian, Norwegian (Bokmål), Polish, Portuguese (Brazil), Romanian, Serbian (Latin), Slovak, Slovenian, Swedish, Turkish and Ukrainian.
`research/tools/dev/check_player_lang.py` checks each of them: every key of the player's files, the printf specifiers, no ASCII double quote, and every character in the player's font (Microsoft YaHei).
That font has no Vietnamese letters (so no Vietnamese) and no Romanian ț with comma below (the Romanian texts use ţ and ş with cedilla).
The pool on the left scrolls; the circle of each row sits inside the row, at its right end.

The list always has 11 languages: the player program shows 11 rows and loads a folder for each, so none can be taken out (a row without a folder would crash the player); a language that is replaced leaves the list.
The Czech and Polish folders of the player (`cz`, `po`) are not used: about three quarters of their texts are still English, so m3pfix brings its own Czech and Polish.

### On the player

- A place is the folder of its value's factory language (`fr` for value 3, and so on); the label the Language list shows for it is that folder's key in the current language's `sysset` file.
- At the first change m3pfix copies all 13 factory folders to `/usr/project/res/m3pfix_lang/orig` (about 1 MB; the root file system had 5 MB free on the owner's player) and checks the copy file by file.
- Each write builds all 11 place folders again as `<folder>.new`, from that copy or, for a language m3pfix brings, from its `resources/m3pfix-player-<code>.txt` (pushed to `/tmp/m3pfix_lang_<code>`, checked by MD5), and gives every folder's `sysset` the labels of the new list (the language's own name, such as "Magyar" or "Čeština", for those m3pfix brings; FiiO's own names for the others).
It checks every label and that every new folder has every file of the English one; only then does it replace the folders one by one, and it writes the list to `/usr/project/res/m3pfix_lang/slots`.
A failure before the replacement changes nothing; a failure during it puts the folder being replaced back.
- The factory list copies the factory folders back, checks every file against the copy and removes `/usr/project/res/m3pfix_lang`.
- The player is stopped for the write and restarted after it; the stored language value does not change, so a player set to the changed place starts in its new language.
The language chosen with the circle is written in the same stop, after the list; a failure before the stop leaves the player running, and the window keeps the edits.
The circle's language is written also when the player's language could not be read (m3pfix tries the read twice).
- Seen on the owner's player (2026-12-23): the reboot itself starts the player once more for about a second, because the factory `/etc/init.d/S95logging` runs `play.sh` whatever its argument, also for the `stop` that `rcK` gives it at shutdown; that short run only reads the language.
- Every language m3pfix brings has every key of the player's own files (`research/tools/dev/check_player_lang.py`), so no text the player asks for is missing.

Tried on a copy of the factory folders on the PC (`tests/test_slots.c` prints the script): a list with the Chinese places swapped, German in French's place and Hungarian in German's; a second list with Hungarian in Italian's; a list whose Hungarian folder lacks a file (stops, nothing replaced); the factory list (every folder identical to the factory one, the copy removed).
