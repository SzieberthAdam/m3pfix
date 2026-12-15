#ifndef M3PFIX_FONT_H
#define M3PFIX_FONT_H

#include <stdbool.h>
#include <stddef.h>
#include "player_patch.h"

/* F13: the player draws all text with one TrueType font, set in /etc/MiniGUI.cfg (factory:
 * /usr/share/minigui/res/font/msyh.ttf, Microsoft YaHei, 28.9 MB, with Chinese, Japanese and Korean).
 * m3pfix can put a custom .ttf/.otf on the data partition (/data/m3pfix_font.ttf) and point the
 * configuration at it; the font guard of the boot script puts the factory font back if the player
 * does not come up with it. Glyphs missing from the custom font are drawn empty. */

typedef struct {
    char name[128];   /* the font's full name from its 'name' table, or the file name */
    size_t size;
    int latin, latin_total;       /* accented Latin letters (Hungarian, German, French, Polish, Czech, ...) */
    int cyrillic, cyrillic_total;
    int greek, greek_total;
    int cjk, cjk_total;           /* a sample of Chinese, Japanese and Korean characters */
    bool ascii;                   /* every printable ASCII character */
} FontInfo;

/* Check that data is a TrueType/OpenType font FreeType can use and count what it covers. */
bool font_check(const unsigned char *data, size_t len, const char *file_name, FontInfo *fi, char *err, int err_size);

/* Keep a checked font as m3pfix-data\font\pending.ttf until the user confirms the install. */
bool font_stage(const char *dropped, FontInfo *fi, LogFn log);
/* Install the staged font on the player and reboot it (needs permanent ADB: its boot script holds the guard). */
bool font_install(PlayerState *st, LogFn log);
/* Point the configuration back at the factory font, delete the custom one and reboot. */
bool font_factory(PlayerState *st, LogFn log);

#endif
