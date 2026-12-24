#ifndef M3PFIX_I18N_H
#define M3PFIX_I18N_H

#include <stdbool.h>
#include <stddef.h>

/* The language of m3pfix's own window (not the player's menus: that is language.h).
 *
 * m3pfix speaks every language the player can be set to (its own 11, and the 28 the Language page adds). The English text in the source is the key:
 * T("Read player") returns the current language's text for it, or the English text when the language has none.
 * N_("...") marks a string in a table (MODS, TOUCH, the page names, ...) that is translated where it is shown, with
 * T(); research/tools/dev/i18n_catalog.py collects both marks into the language files.
 *
 * The translations are the files resources/lang/m3pfix-lang-<code>.txt, built into m3pfix.exe (m3pfix stays one
 * portable .exe); a file of the same name next to m3pfix.exe wins (resources.h), so a translation can be corrected
 * without a rebuild. Format:
 *   # comment
 *   en <the English text>
 *   tr <the translation>          (empty or missing: the English text is shown)
 * In both, \n is a line break and \\ a backslash.
 *
 * The choice is kept in m3pfix.settings next to m3pfix.exe (language=<code>); without it m3pfix starts in the
 * language of Windows when it has it, otherwise in English. */

#define N_(s) s

enum { UI_LANG_COUNT = 39 };

typedef struct {
    const char *code;    /* the player's folder name in /usr/project/res/language (en, de, zh_CN, ...) */
    const char *native;  /* the language's own name, as the language menu shows it */
    const char *english; /* its English name */
} UiLanguage;

/* The player's own 11 in the order of its Language menu, then Hungarian, then the others by English name. */
extern const UiLanguage UI_LANGUAGES[UI_LANG_COUNT];

/* Pick the language (settings file, else Windows, else English) and load its texts. */
void i18n_init(void);
/* The index in UI_LANGUAGES of the language in use. */
int i18n_current(void);
/* Switch to a language, load its texts and save the choice in m3pfix.settings. Returns false when the choice
 * could not be saved (the language is still switched); err says why. */
bool i18n_set(int index, char *err, int err_size);
/* The text of the current language for the English text en (en itself when there is none). */
const char *T(const char *en);
/* Every translated text of the current language, one after another (for the font's character set); "" for
 * English. */
const char *i18n_all_text(void);

/* The texts of one language file in memory: the number of entries, and for each its English text and translation
 * (for tests/test_i18n.c). Returns NULL on a format error (err says where). Free with i18n_free_pairs. */
typedef struct { char *en, *tr; } I18nPair;
I18nPair *i18n_parse(const char *text, int *count, char *err, int err_size);
void i18n_free_pairs(I18nPair *pairs, int count);

#endif
