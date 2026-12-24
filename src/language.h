#ifndef M3PFIX_LANGUAGE_H
#define M3PFIX_LANGUAGE_H

#include <stdbool.h>
#include "eq.h"
#include "player_patch.h"

/* The player's menu language. The player keeps it in /data/userfs/song.db, table LANGUAGE (one row, one INT),
 * and reads it at start-up; the value indexes its list of language folders in /usr/project/res/language:
 *   0 zh_CN  1 zh_TW  2 en  3 fr  4 de  5 ja  6 ko  7 ru  8 es  9 th  10 it
 * The player has no sqlite3 program, so m3pfix finds the table in the schema (page 1, and the pages under it once the
 * schema has grown past one page) and reads and rewrites the table's one page itself. */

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

/* Language slots (F23). Each of the 11 values is a slot: the folder of its factory language,
 * /usr/project/res/language/<LANGUAGES' code for the value>, and the label the player's Language list shows for it
 * (the key of that code in the current language's sysset file). m3pfix can put another language's texts into a
 * slot and relabel it in every folder; the player program does not change (a 12th value would crash the stock
 * player, research/investigations/F23.md). Rules: English (value 2), the two Chinese slots (0, 1: Chinese date layout
 * and guide pictures) and the Japanese and Korean slots (5, 6: a CJK dialog layout) keep their factory language; the
 * other six (3, 4, 7-10) take any of French, German, Russian, Spanish, Thai, Italian and Hungarian
 * (resources/m3pfix-player-hu.txt), in any order. A language is in at most one slot.
 * On the player: the factory folders are kept in /usr/project/res/m3pfix_lang/orig (copied at the first change),
 * the assignment in /usr/project/res/m3pfix_lang/slots; the factory list puts the folders back and removes both. */
typedef struct {
    const char *code;    /* the language's factory folder, or "hu" */
    const char *native;  /* its name in the player's Language list (as FiiO's sysset files write it) */
    const char *name;    /* English name */
    bool bundled;        /* its texts come from m3pfix (resources/m3pfix-player-<code>.txt), not from a factory folder */
} SlotLanguage;
enum { SLOT_COUNT = 11, SLOT_LANGUAGE_COUNT = 39, SLOT_ENGLISH = 2 };
extern const SlotLanguage SLOT_LANGUAGES[SLOT_LANGUAGE_COUNT];
/* For each value, the code of the language in it. */
typedef char LangSlots[SLOT_COUNT][8];

void slots_factory(LangSlots s);
/* The same languages in the same places (compares the codes, not the bytes after them). */
bool slots_equal(const LangSlots a, const LangSlots b);
bool slots_is_factory(const LangSlots s);
const SlotLanguage *slot_language(const char *code);
/* A slot that keeps its factory language; a language that stays in its factory slot. */
bool slot_fixed(int slot);
bool slot_language_fixed(const char *code);
/* Whether the language may go into the slot (the rules above, uniqueness aside). */
bool slot_allows(int slot, const char *code);
/* The whole assignment against the rules; why says the first problem. */
bool slots_valid(const LangSlots s, char *why, int why_size);
/* Read the assignment from the player (factory when m3pfix never changed it). */
bool slots_read(LangSlots s, char *err, int err_size);
/* The shell script slots_set runs on the player (for tests/test_slots.c); eq: the EQ presets' names to put into the
 * eq texts of every folder (eq.h; NULL or factory names: the folders' own). */
void slots_script(const LangSlots s, const EqSet *eq, char *script, size_t size);
/* The EQ presets' names (key and own name) the player's folders hold (/usr/project/res/m3pfix_lang/eq; factory when
 * missing); curves and customs of e stay. */
bool eq_names_read(EqSet *e, char *err, int err_size);
/* Stop the player if it runs (as for a language change). */
bool lang_stop_player(LogFn log);
/* With the player stopped: write the list's folders with the EQ names, and check them. */
bool lang_files_write_stopped(const LangSlots s, const EqSet *eq, LogFn log);
/* Stop the player, write the assignment (s; NULL: unchanged; eq: the EQ names the folders keep) and the language it starts in (value, a place of the list;
 * -1: unchanged), check both, and reboot the player; *restarted says whether it got that far (a failure before the
 * stop leaves the player running). */
bool slots_set(const LangSlots s, const EqSet *eq, int value, bool *restarted, LogFn log);

#endif
