#include <ctype.h>
#include <stdio.h>
#include <string.h>
#include "charsets.h"
#include "i18n.h"
#include "iconv_names.h"

const char *const CS_FACTORY[CS_SLOTS] = {
    "GBK",       "GB2312",          "BIG5",            "EUC-CN",          "ISO-2022-CN", "GB18030", "BIG5-HKSCS",
    "HZ",        "CP936",           "CP950",           "BIG5-HKSCS:2004", "BIG5-HKSCS:2001",
    "BIG5-HKSCS:1999", "ISO-2022-CN-EXT", "EUC-KR",    "CP949",           "ISO-2022-KR", "JOHAB",   "SHIFT_JIS",
    "SHIFT_JIS", "CP932"};

/* Single-byte Windows code pages accept almost every byte, so the first one in the list wins
 * nearly always. That is why each regional preset puts exactly its own code page on top, with
 * the matching ISO-8859 code page second (it catches the few bytes the Windows one leaves undefined). */
const CsPreset CS_PRESETS[] = {
    {N_("Factory setting (Chinese first)"),
     N_("As shipped by FiiO. Old tags in Chinese (GBK) show correctly; accented European letters usually do not."),
     {NULL}},
    {N_("Central European"),
     N_("Hungarian, Polish, Czech, Slovak, Slovenian, Croatian, Bosnian, Serbian (Latin), Romanian, Albanian."),
     {"CP1250", "ISO-8859-2", NULL}},
    {N_("Western European and Americas"),
     N_("English, German, French, Spanish, Portuguese, Italian, Dutch, Danish, Norwegian, Swedish, Finnish, Icelandic, "
     "Catalan, Irish, Indonesian, Malay, Swahili."),
     {"CP1252", "ISO-8859-15", NULL}},
    {N_("Cyrillic"),
     N_("Russian, Ukrainian, Belarusian, Bulgarian, Serbian (Cyrillic), Macedonian, Kazakh, Kyrgyz, Mongolian."),
     {"CP1251", "KOI8-R", NULL}},
    {N_("Greek"), N_("Greek."), {"CP1253", "ISO-8859-7", NULL}},
    {N_("Turkish"), N_("Turkish, Azerbaijani (Latin)."), {"CP1254", "ISO-8859-9", NULL}},
    {N_("Baltic"), N_("Estonian, Latvian, Lithuanian."), {"CP1257", "ISO-8859-13", NULL}},
    {N_("Hebrew"), N_("Hebrew, Yiddish."), {"CP1255", "ISO-8859-8", NULL}},
    {N_("Arabic"), N_("Arabic, Persian (Farsi), Urdu."), {"CP1256", "ISO-8859-6", NULL}},
    {N_("Vietnamese"), N_("Vietnamese."), {"CP1258", NULL}},
    {N_("Thai"), N_("Thai."), {"CP874", "TIS-620", NULL}},
    {N_("Japanese"), N_("Japanese."), {"CP932", "SHIFT_JIS", "EUC-JP", NULL}},
    {N_("Korean"), N_("Korean."), {"CP949", "EUC-KR", "JOHAB", NULL}},
    {N_("Chinese (Traditional)"), N_("Taiwan, Hong Kong, Macau."), {"CP950", "BIG5", "BIG5-HKSCS", NULL}},
    {N_("Chinese (Simplified)"), N_("Mainland China, Singapore. Same as the factory setting."), {"GBK", NULL}},
};
const int CS_PRESET_COUNT = sizeof CS_PRESETS / sizeof CS_PRESETS[0];

const CsInfo CS_COMMON[] = {
    {"CP1250", N_("Windows Central European")},
    {"ISO-8859-2", N_("ISO Central European (Latin-2)")},
    {"CP1252", N_("Windows Western European")},
    {"ISO-8859-1", N_("ISO Western European (Latin-1)")},
    {"ISO-8859-15", N_("ISO Western European with euro (Latin-9)")},
    {"CP1251", N_("Windows Cyrillic")},
    {"KOI8-R", N_("Russian KOI8-R")},
    {"KOI8-U", N_("Ukrainian KOI8-U")},
    {"CP866", N_("DOS Cyrillic")},
    {"CP1253", N_("Windows Greek")},
    {"ISO-8859-7", N_("ISO Greek")},
    {"CP1254", N_("Windows Turkish")},
    {"ISO-8859-9", N_("ISO Turkish (Latin-5)")},
    {"CP1257", N_("Windows Baltic")},
    {"ISO-8859-13", N_("ISO Baltic (Latin-7)")},
    {"CP1255", N_("Windows Hebrew")},
    {"ISO-8859-8", N_("ISO Hebrew")},
    {"CP1256", N_("Windows Arabic")},
    {"ISO-8859-6", N_("ISO Arabic")},
    {"CP1258", N_("Windows Vietnamese")},
    {"CP874", N_("Windows Thai")},
    {"TIS-620", N_("Thai TIS-620")},
    {"ISO-8859-16", N_("ISO South-Eastern European (Romanian, Latin-10)")},
    {"ISO-8859-3", N_("ISO South European (Maltese, Esperanto)")},
    {"ISO-8859-4", N_("ISO North European (Latin-4)")},
    {"ISO-8859-10", N_("ISO Nordic (Latin-6)")},
    {"ISO-8859-14", N_("ISO Celtic (Latin-8)")},
    {"ARMSCII-8", N_("Armenian")},
    {"GEORGIAN-PS", N_("Georgian")},
    {"MACINTOSH", N_("Mac Roman (old Mac files)")},
    {"MACCENTRALEUROPE", N_("Mac Central European")},
    {"CP850", N_("DOS Western European")},
    {"GBK", N_("Chinese Simplified (GBK)")},
    {"GB18030", N_("Chinese Simplified (GB18030)")},
    {"GB2312", N_("Chinese Simplified (GB2312)")},
    {"CP936", N_("Chinese Simplified (Windows)")},
    {"EUC-CN", N_("Chinese Simplified (EUC-CN)")},
    {"HZ", N_("Chinese Simplified (HZ)")},
    {"ISO-2022-CN", N_("Chinese (ISO-2022-CN)")},
    {"ISO-2022-CN-EXT", N_("Chinese (ISO-2022-CN-EXT)")},
    {"BIG5", N_("Chinese Traditional (Big5)")},
    {"CP950", N_("Chinese Traditional (Windows)")},
    {"BIG5-HKSCS", N_("Chinese Traditional, Hong Kong")},
    {"BIG5-HKSCS:2004", N_("Chinese Traditional, Hong Kong 2004")},
    {"BIG5-HKSCS:2001", N_("Chinese Traditional, Hong Kong 2001")},
    {"BIG5-HKSCS:1999", N_("Chinese Traditional, Hong Kong 1999")},
    {"CP932", N_("Japanese (Windows)")},
    {"SHIFT_JIS", N_("Japanese (Shift JIS)")},
    {"EUC-JP", N_("Japanese (EUC-JP)")},
    {"CP949", N_("Korean (Windows)")},
    {"EUC-KR", N_("Korean (EUC-KR)")},
    {"JOHAB", N_("Korean (Johab)")},
    {"ISO-2022-KR", N_("Korean (ISO-2022-KR)")},
};
const int CS_COMMON_COUNT = sizeof CS_COMMON / sizeof CS_COMMON[0];

static bool ieq(const char *a, const char *b)
{
    for (; *a && *b; a++, b++)
        if (toupper((unsigned char)*a) != toupper((unsigned char)*b)) return false;
    return *a == *b;
}

const char *cs_describe(const char *name)
{
    for (int i = 0; i < CS_COMMON_COUNT; i++)
        if (ieq(name, CS_COMMON[i].name)) return CS_COMMON[i].desc;
    return NULL;
}

static void set_slot(CsTable t, int i, const char *name)
{
    memset(t[i], 0, CS_SLOT_SIZE);
    snprintf(t[i], CS_SLOT_SIZE, "%s", name);
}

void cs_factory(CsTable t)
{
    for (int i = 0; i < CS_SLOTS; i++) set_slot(t, i, CS_FACTORY[i]);
}

void cs_apply_preset(CsTable t, int preset)
{
    const CsPreset *p = &CS_PRESETS[preset];
    /* A preset whose own names only repeat the start of the factory list ("Factory setting", "Chinese
     * (Simplified)") is the factory table itself: give it byte for byte, including the factory's duplicate
     * SHIFT_JIS that the merge below would skip, so that m3pfix sees the factory state. */
    bool prefix = true;
    for (int k = 0; k < 4 && p->first[k]; k++)
        if (!ieq(p->first[k], CS_FACTORY[k])) prefix = false;
    if (prefix) {
        cs_factory(t);
        return;
    }
    int n = 0;
    for (int k = 0; k < 4 && p->first[k] && n < CS_SLOTS; k++) set_slot(t, n++, p->first[k]);
    for (int f = 0; f < CS_SLOTS && n < CS_SLOTS; f++) {
        bool dup = false;
        for (int j = 0; j < n; j++)
            if (ieq(t[j], CS_FACTORY[f])) dup = true;
        if (!dup) set_slot(t, n++, CS_FACTORY[f]);
    }
    /* presets push at most 3 extra names in front of 20 distinct factory names, so the tail of
     * the factory list drops off; if something is still missing, repeat the last name */
    while (n < CS_SLOTS) {
        set_slot(t, n, t[n - 1]);
        n++;
    }
}

bool cs_name_valid(const char *name)
{
    size_t len = strlen(name);
    if (len == 0 || len > CS_NAME_MAX) return false;
    for (size_t i = 0; i < len; i++) {
        unsigned char c = (unsigned char)name[i];
        if (!(isalnum(c) || c == '-' || c == '_' || c == ':' || c == '.')) return false;
    }
    for (size_t i = 0; i < ICONV_NAME_COUNT; i++)
        if (ieq(name, ICONV_NAMES[i])) return true;
    return false;
}

int cs_validate(const CsTable t, char *why, int why_size)
{
    for (int i = 0; i < CS_SLOTS; i++) {
        if (t[i][0] == 0) {
            snprintf(why, why_size, "Row %d is empty. Every row needs an encoding name.", i + 1);
            return i;
        }
        if (!cs_name_valid(t[i])) {
            snprintf(why, why_size, "Row %d: \"%s\" is not an encoding the player knows.", i + 1, t[i]);
            return i;
        }
    }
    return -1;
}

void cs_to_bytes(const CsTable t, unsigned char out[CS_TABLE_BYTES])
{
    memset(out, 0, CS_TABLE_BYTES);
    for (int i = 0; i < CS_SLOTS; i++) memcpy(out + i * CS_SLOT_SIZE, t[i], strnlen(t[i], CS_NAME_MAX));
}

bool cs_from_bytes(const unsigned char in[CS_TABLE_BYTES], CsTable t)
{
    for (int i = 0; i < CS_SLOTS; i++) {
        const unsigned char *s = in + i * CS_SLOT_SIZE;
        int len = 0;
        while (len < CS_SLOT_SIZE && s[len]) len++;
        if (len == 0 || len == CS_SLOT_SIZE) return false;
        for (int k = 0; k < len; k++)
            if (s[k] < 0x21 || s[k] > 0x7e) return false;
        memset(t[i], 0, CS_SLOT_SIZE);
        memcpy(t[i], s, len);
    }
    return true;
}
