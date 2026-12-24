#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "resources.h"

/* file name in resources/ -> resource name in src/m3pfix.rc (keep the two lists in step) */
static const struct { const char *file, *res; } BUILT_IN[] = {
    {"m3pfix-firmware-urls.txt", "FIRMWARE_URLS"},
    {"m3pfix-cover-too-large.png", "COVER_TOO_LARGE"},
    {"m3pfix-lock96.png", "LOCK96"},
    {"m3pfix-lock52.png", "LOCK52"},
    /* the player's menu texts in the languages m3pfix brings (F23, language.h) */
    {"m3pfix-player-hu.txt", "PLAYER_HU"},
    {"m3pfix-player-sq.txt", "PLAYER_SQ"},
    {"m3pfix-player-be.txt", "PLAYER_BE"},
    {"m3pfix-player-bg.txt", "PLAYER_BG"},
    {"m3pfix-player-ca.txt", "PLAYER_CA"},
    {"m3pfix-player-hr.txt", "PLAYER_HR"},
    {"m3pfix-player-cs.txt", "PLAYER_CS"},
    {"m3pfix-player-da.txt", "PLAYER_DA"},
    {"m3pfix-player-nl.txt", "PLAYER_NL"},
    {"m3pfix-player-et.txt", "PLAYER_ET"},
    {"m3pfix-player-fi.txt", "PLAYER_FI"},
    {"m3pfix-player-gl.txt", "PLAYER_GL"},
    {"m3pfix-player-el.txt", "PLAYER_EL"},
    {"m3pfix-player-is.txt", "PLAYER_IS"},
    {"m3pfix-player-id.txt", "PLAYER_ID"},
    {"m3pfix-player-lv.txt", "PLAYER_LV"},
    {"m3pfix-player-lt.txt", "PLAYER_LT"},
    {"m3pfix-player-mk.txt", "PLAYER_MK"},
    {"m3pfix-player-nb.txt", "PLAYER_NB"},
    {"m3pfix-player-pl.txt", "PLAYER_PL"},
    {"m3pfix-player-pt.txt", "PLAYER_PT"},
    {"m3pfix-player-ro.txt", "PLAYER_RO"},
    {"m3pfix-player-sr.txt", "PLAYER_SR"},
    {"m3pfix-player-sk.txt", "PLAYER_SK"},
    {"m3pfix-player-sl.txt", "PLAYER_SL"},
    {"m3pfix-player-sv.txt", "PLAYER_SV"},
    {"m3pfix-player-tr.txt", "PLAYER_TR"},
    {"m3pfix-player-uk.txt", "PLAYER_UK"},
    /* the translations of the window (i18n.h) */
    {"m3pfix-lang-zh_CN.txt", "LANG_ZH_CN"},
    {"m3pfix-lang-zh_TW.txt", "LANG_ZH_TW"},
    {"m3pfix-lang-ja.txt", "LANG_JA"},
    {"m3pfix-lang-ko.txt", "LANG_KO"},
    {"m3pfix-lang-fr.txt", "LANG_FR"},
    {"m3pfix-lang-de.txt", "LANG_DE"},
    {"m3pfix-lang-es.txt", "LANG_ES"},
    {"m3pfix-lang-th.txt", "LANG_TH"},
    {"m3pfix-lang-ru.txt", "LANG_RU"},
    {"m3pfix-lang-it.txt", "LANG_IT"},
    {"m3pfix-lang-hu.txt", "LANG_HU"},
    {"m3pfix-lang-sq.txt", "LANG_SQ"},
    {"m3pfix-lang-be.txt", "LANG_BE"},
    {"m3pfix-lang-bg.txt", "LANG_BG"},
    {"m3pfix-lang-ca.txt", "LANG_CA"},
    {"m3pfix-lang-hr.txt", "LANG_HR"},
    {"m3pfix-lang-cs.txt", "LANG_CS"},
    {"m3pfix-lang-da.txt", "LANG_DA"},
    {"m3pfix-lang-nl.txt", "LANG_NL"},
    {"m3pfix-lang-et.txt", "LANG_ET"},
    {"m3pfix-lang-fi.txt", "LANG_FI"},
    {"m3pfix-lang-gl.txt", "LANG_GL"},
    {"m3pfix-lang-el.txt", "LANG_EL"},
    {"m3pfix-lang-is.txt", "LANG_IS"},
    {"m3pfix-lang-id.txt", "LANG_ID"},
    {"m3pfix-lang-lv.txt", "LANG_LV"},
    {"m3pfix-lang-lt.txt", "LANG_LT"},
    {"m3pfix-lang-mk.txt", "LANG_MK"},
    {"m3pfix-lang-nb.txt", "LANG_NB"},
    {"m3pfix-lang-pl.txt", "LANG_PL"},
    {"m3pfix-lang-pt.txt", "LANG_PT"},
    {"m3pfix-lang-ro.txt", "LANG_RO"},
    {"m3pfix-lang-sr.txt", "LANG_SR"},
    {"m3pfix-lang-sk.txt", "LANG_SK"},
    {"m3pfix-lang-sl.txt", "LANG_SL"},
    {"m3pfix-lang-sv.txt", "LANG_SV"},
    {"m3pfix-lang-tr.txt", "LANG_TR"},
    {"m3pfix-lang-uk.txt", "LANG_UK"},
};

void res_exe_dir(char *out, int size)
{
    char exe[MAX_PATH];
    DWORD n = GetModuleFileNameA(NULL, exe, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) exe[0] = 0;
    char *slash = strrchr(exe, '\\');
    if (slash) slash[1] = 0;
    else exe[0] = 0;
    snprintf(out, size, "%s", exe);
}

static unsigned char *copy_nul(const void *data, size_t n, size_t *len)
{
    unsigned char *b = malloc(n + 1);
    if (!b) return NULL;
    memcpy(b, data, n);
    b[n] = 0;
    if (len) *len = n;
    return b;
}

unsigned char *res_load(const char *name, size_t *len, bool *from_file)
{
    if (from_file) *from_file = false;
    char dir[MAX_PATH], path[MAX_PATH + 128];
    res_exe_dir(dir, sizeof dir);
    snprintf(path, sizeof path, "%s%s", dir, name);
    FILE *f = fopen(path, "rb");
    if (f) {                                                   /* the file next to m3pfix.exe wins */
        fseek(f, 0, SEEK_END);
        long n = ftell(f);
        fseek(f, 0, SEEK_SET);
        unsigned char *b = n >= 0 ? malloc((size_t)n + 1) : NULL;
        if (b && fread(b, 1, (size_t)n, f) == (size_t)n) {
            fclose(f);
            b[n] = 0;
            if (len) *len = (size_t)n;
            if (from_file) *from_file = true;
            return b;
        }
        free(b);
        fclose(f);
    }
    for (size_t i = 0; i < sizeof BUILT_IN / sizeof BUILT_IN[0]; i++) {
        if (_stricmp(name, BUILT_IN[i].file) != 0) continue;
        HRSRC r = FindResourceA(NULL, BUILT_IN[i].res, MAKEINTRESOURCEA(10)); /* RT_RCDATA */
        HGLOBAL g = r ? LoadResource(NULL, r) : NULL;
        const void *p = g ? LockResource(g) : NULL;
        if (p) return copy_nul(p, SizeofResource(NULL, r), len);
    }
    return NULL;
}
