# Menu language

| | |
| --- | --- |
| m3pfix switch | "Player language" on the Language page: pick a language, then "Set on the player" and confirm (`lang_set`, job `JOB_LANGUAGE`) |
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
4. Finds the table's root page in `sqlite_master` (on page 1), checks that the table is one leaf page with one row, and builds the page again with that row: payload 3 bytes, the old rowid, record header `[2, 1]` (one 8-bit integer), the value.
   The rest of the usable page is zeroed. In page 1 it adds one to the file change counter (offset 24) and sets "version valid for" (offset 92) to the same number.
5. Uploads each page to `/tmp`, checks its MD5, writes it in place with `dd ... conv=notrunc`, syncs and checks the MD5 of the page read back from `song.db`.
6. Reads the language again and compares it, then restarts the player (it restarts also when a step failed, because the player was stopped).

## Tests

- `tests/test_language.c` applies the same change to a copy of `song.db` on the PC.
  On a copy of the owner's database the result passed SQLite's `PRAGMA integrity_check` for the values 0, 1, 5, 10, also after SQLite itself had stored 0 or 1 (which it writes in a shorter form), and the 796 songs were unchanged.
- Reading the language from the player (read-only) returned 2 = English, matching its menus.

## Adding languages

Languages the player does not have (for example Hungarian) need a new folder of translated text files in `/usr/project/res/language` and a place in the player's language list; that is planned, and the list on the Language page is where they will appear.
