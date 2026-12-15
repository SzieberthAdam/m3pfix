# B8c — The resume table is recreated after it is read

← [Research index](../README.md)

## Status

Part of the B8 fix ([B8](B8.md), m3pfix switch "Resume: read the saved song once", `MOD_RESUME`): B8 calls FiiO's unused `restore_mem_play` right after the saved song has been read, and this report covers why that function has to be repaired for it.
As FiiO left it, it drops `MEMORY_PLAY` and then tries to recreate it on a closed database, so the table would stay missing, the next power-off could not save, and resume would forget the song at every start.
The fix swaps two existing calls (3 words in all with the hook, no code cave).
On the owner's player (player MD5 `14d8c1e02080124973652ecdbf7f8949`, 2026-12-15); resume itself is not checked yet.

## Findings

### The database handle

- `get_db` (0x475018) locks the mutex at `DB+0x18`; if the open flag `DB+0xc` is 0 it sets the count `DB+0x30` to 0, runs `sqlite3_open("/data/userfs/song.db")`, sets `DB+0xc = 1` and the count to 1; otherwise it increments the count.
- `release_db` (0x476130) decrements the count when the database is open; at 0 or below it calls `sqlite3_close` and, if that succeeds, clears `DB+0xc`.
- `ExecSql` (0x47647c) refuses when `DB+0xc` is 0: it prints `Failed to ExecSql %s ,because SONG DB is not opened` to stderr (not to `app.log`) and returns -1.
- `create_memory_play_tab` (0x483110) is a bare `ExecSql("CREATE TABLE MEMORY_PLAY(...)")` (no `IF NOT EXISTS`, no `get_db` of its own); its other two callers (`init_memory_play` 0x4338c8, `load_memory_play` 0x43368c) call it between `get_db` and `release_db`.

### FiiO's `restore_mem_play`

- `init_memory_play` holds and releases the database around its own create-if-missing, then `load_memory_play` holds and releases it around the `SELECT`.
- `restore_mem_play` (0x433938) calls `drop_mem_play_table` (0x433974: `get_db`, `ExecSql("DROP TABLE MEMORY_PLAY")`, `release_db`) and only afterwards `create_memory_play_tab`.
- If nobody else holds a reference at that moment, the `release_db` in `drop_mem_play_table` closes the database and the `CREATE` is refused.
- `drop_mem_play_table` has one caller (`restore_mem_play`), and `restore_mem_play` has none in the stock player (`xrefs.py`); the `DROP TABLE MEMORY_PLAY` string (0x9f90ac) is referenced only by `drop_mem_play_table`.
So FiiO never ran this path, and calling it unrepaired loses the table.

### The power-off save

- `save_memory_play` (0x483188) calls `get_db`, but never `CheckTableExist` or `create_memory_play_tab`.
- With the table missing, `clear_memory_play_info` (`DELETE FROM MEMORY_PLAY`) and the `INSERT` fail in `sqlite3_prepare_v2`; the function logs the error and returns normally, so the shutdown goes on and nothing is saved.
- At the next start `init_memory_play` creates an empty table (create-if-missing), `load_memory_play` finds no row, and the hook drops it again.
Result: with the hook alone resume never works, whatever the holder situation at the next power-off.

### On the device (read-only, 2026-12-10, with the hook alone)

- `song.db` pulled while the player was running (uptime about 8 minutes) and read with `research/work/B8c/scripts/inspect_db.py`: `PLAYCONFIG.RM = 1` (resume "song"), and the table `MEMORY_PLAY` does not exist.
Since `init_memory_play` creates the table if it is missing before the drop, a missing table during a run means the drop ran and the recreate failed.
- `app.log` has a power-off save that failed this way: `save_memory_play` logs the playing file and `get is db resource : 2`, then both `clear_memory_play_info` and the `INSERT` log `sqlite3_prepare_v2 failed : SQL logic error or missing database`.
The `ExecSql` refusal itself goes to stderr, so it cannot be in `app.log`.

## Fix

Hold the database from the `DROP` to the `CREATE` by swapping two calls in the two dead functions.

```text
0x4338f8 init_memory_play:    b 0x433904               -> jal restore_mem_play      (the hook, see B8)
0x433950 restore_mem_play:    jal create_memory_play_tab -> jal release_db
0x4339b0 drop_mem_play_table: jal release_db            -> jal create_memory_play_tab
```

The sequence becomes `get_db`, `DROP TABLE MEMORY_PLAY`, `CREATE TABLE MEMORY_PLAY`, `release_db`: one reference taken, one released.
The original intent is kept: the row is read once, then deleted, so a song that hangs on resume cannot hang every start; a normal power-off saves a new row into the recreated table.

## Patch

Spec: `research/work/B8c/patch.json` (stock MD5 `f52f17c351ec086b91154b490472d198`, stock plus these three words `db0b36b665a48ae53fe93872b04538f4`).
Generator: `research/work/B8c/scripts/gen_b8c.py <stock player> research/work/B8c`; it checks the three original words and both delay slots (`nop`), and emulates `restore_mem_play` instruction by instruction from a closed database, with the hook alone and with all three words, with `get_db`, `release_db`, `ExecSql` and `create_memory_play_tab` stubbed:

```text
== hook alone: restore_mem_play from a closed database
   get_db                                   db open 1, ok True
   ExecSql(DROP TABLE MEMORY_PLAY)          db open 1, ok True
   release_db
   create_memory_play_tab                   db open 0, ok False
   final refcount 0, open 0
== B8c: restore_mem_play from a closed database
   get_db                                   db open 1, ok True
   ExecSql(DROP TABLE MEMORY_PLAY)          db open 1, ok True
   create_memory_play_tab                   db open 1, ok True
   release_db
   final refcount 0, open 0
```

Check: `research/work/B8c/scripts/apply_check.py <stock player> research/work/B8c/player_b8c.bin` checks every `orig`, writes the copy, checks `patched_md5`, and lists the three functions before and after:

```text
== restore_mem_play after
    433948: 5dce100c  jal     0x433974  ; drop_mem_play_table
    43394c: 00000000  nop
    433950: 4cd8110c  jal     0x476130  ; release_db                (was 440c120c jal create_memory_play_tab)
    433954: 00000000  nop
    433958: 1800c2af  sw      $v0, 0x18($fp)
== drop_mem_play_table after
    433984: 06d4110c  jal     0x475018  ; get_db
    ...
    4339a4: 1fd9110c  jal     0x47647c  ; ExecSql                   (DROP TABLE MEMORY_PLAY)
    4339a8: 00000000  nop
    4339ac: 1c00c2af  sw      $v0, 0x1c($fp)
    4339b0: 440c120c  jal     0x483110  ; create_memory_play_tab    (was 4cd8110c jal release_db)
    4339b4: 00000000  nop
    4339b8: 1c00c28f  lw      $v0, 0x1c($fp)
```

Why it is safe:

- Both changed words are calls with a `nop` delay slot, replaced by calls with the same convention (no arguments; `create_memory_play_tab` and `release_db` only clobber `$v0` and caller-saved registers).
- `drop_mem_play_table` still returns the `DROP` result from its stack slot `0x1c($fp)`; `restore_mem_play` stores `release_db`'s 0 instead of the create result in a slot nobody reads, and `init_memory_play` ignores the return value.
- If the `DROP` fails (table missing), the plain `CREATE TABLE` still creates it; if `get_db` cannot open the database, it does not count a reference and `release_db` does nothing (as in the stock code).
- Both functions are reached only through the hook, so nothing else changes.
- No code cave.
`research/work/combined/scripts/check_all.py` reports no overlap with the other mods (`research/work/B8/patch.json` holds the same hook word).

Side effects: a crash, hang or power loss loses the resume point; a power loss exactly between the `DROP` and the `CREATE` leaves the table missing until the next start, whose `init_memory_play` recreates it.

## Proposed on-device tests

1. With B8 on, keep Play settings → memory play on ("song" or "position").
2. Start the player, then pull `song.db` read-only and run `python -E -P research/work/B8c/scripts/inspect_db.py research/work/B8c/song.db`: `MEMORY_PLAY exists: True`, 0 rows (it was just read and recreated).
3. Play a song to about 1:00 (with "position"), then power off normally.
4. Power on: the same song must resume (and, with "position", from about 1:00).
5. Right after that start, pull `song.db` again: `MEMORY_PLAY` exists and has 0 rows (read once, then deleted); `app.log` has no `sqlite3_prepare_v2 failed` near `save_memory_play` from the power-off.
6. Hang scenario of B8, on a copy: with the player stopped (`sync; kill -9`), seed one `MEMORY_PLAY` row with a very large `POSITION` for a known file, start the player, and confirm that it gets past the seek (with B8b, after at most 10 s) and that the row is gone after the start while the table remains.
7. Power off normally and start once more: resume of the song played last works again.

## Open questions

- Which other holder had the database open during the failed save (`get is db resource : 2`) was not traced; the fix does not depend on it.
- The `app.log` timestamps (2026-12-4) do not match the file dates (2026-12-10), so the failed save could not be tied to a specific boot; the missing table in the running player is the decisive evidence.
