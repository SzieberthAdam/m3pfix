#ifndef M3PFIX_LANGUAGE_H
#define M3PFIX_LANGUAGE_H

#include <stdbool.h>
#include "player_patch.h"

/* The player's menu language. The player keeps it in /data/userfs/song.db, table LANGUAGE (one row, one INT),
 * and reads it at start-up; the value indexes its list of language folders in /usr/project/res/language:
 *   0 zh_CN  1 zh_TW  2 en  3 fr  4 de  5 ja  6 ko  7 ru  8 es  9 th  10 it
 * The player has no sqlite3 program, so m3pfix reads and rewrites that one table page itself. */

#define LANG_COUNT 11

typedef struct {
    int value;          /* the number stored in song.db */
    const char *code;   /* folder in /usr/project/res/language */
    const char *name;   /* English name */
} Language;

/* In the order of the player's own Language menu. */
extern const Language LANGUAGES[LANG_COUNT];
/* The entry for a stored value, or NULL. */
const Language *lang_by_value(int value);

/* Read the stored language (read-only; the player keeps running). */
bool lang_read(int *value, char *err, int err_size);
/* Stop the player, store the language, check it, and reboot the player (it starts in the new language). */
bool lang_set(int value, LogFn log);
/* The same change on a whole song.db image in memory (for tests/test_language.c). */
bool lang_patch_image(unsigned char *db, size_t len, int value, char *err, int err_size);

#endif
