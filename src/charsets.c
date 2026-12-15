#include <ctype.h>
#include <stdio.h>
#include <string.h>
#include "charsets.h"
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
    {"Factory setting (Chinese first)",
     "As shipped by FiiO. Old tags in Chinese (GBK) show correctly; accented European letters usually do not.",
     {NULL}},
    {"Central European",
     "Hungarian, Polish, Czech, Slovak, Slovenian, Croatian, Bosnian, Serbian (Latin), Romanian, Albanian.",
     {"CP1250", "ISO-8859-2", NULL}},
    {"Western European and Americas",
     "English, German, French, Spanish, Portuguese, Italian, Dutch, Danish, Norwegian, Swedish, Finnish, Icelandic, "
     "Catalan, Irish, Indonesian, Malay, Swahili.",
     {"CP1252", "ISO-8859-15", NULL}},
    {"Cyrillic",
     "Russian, Ukrainian, Belarusian, Bulgarian, Serbian (Cyrillic), Macedonian, Kazakh, Kyrgyz, Mongolian.",
     {"CP1251", "KOI8-R", NULL}},
    {"Greek", "Greek.", {"CP1253", "ISO-8859-7", NULL}},
    {"Turkish", "Turkish, Azerbaijani (Latin).", {"CP1254", "ISO-8859-9", NULL}},
    {"Baltic", "Estonian, Latvian, Lithuanian.", {"CP1257", "ISO-8859-13", NULL}},
    {"Hebrew", "Hebrew, Yiddish.", {"CP1255", "ISO-8859-8", NULL}},
    {"Arabic", "Arabic, Persian (Farsi), Urdu.", {"CP1256", "ISO-8859-6", NULL}},
    {"Vietnamese", "Vietnamese.", {"CP1258", NULL}},
    {"Thai", "Thai.", {"CP874", "TIS-620", NULL}},
    {"Japanese", "Japanese.", {"CP932", "SHIFT_JIS", "EUC-JP", NULL}},
    {"Korean", "Korean.", {"CP949", "EUC-KR", "JOHAB", NULL}},
    {"Chinese (Traditional)", "Taiwan, Hong Kong, Macau.", {"CP950", "BIG5", "BIG5-HKSCS", NULL}},
    {"Chinese (Simplified)", "Mainland China, Singapore. Same as the factory setting.", {"GBK", NULL}},
};
const int CS_PRESET_COUNT = sizeof CS_PRESETS / sizeof CS_PRESETS[0];

const CsInfo CS_COMMON[] = {
    {"CP1250", "Windows Central European"},
    {"ISO-8859-2", "ISO Central European (Latin-2)"},
    {"CP1252", "Windows Western European"},
    {"ISO-8859-1", "ISO Western European (Latin-1)"},
    {"ISO-8859-15", "ISO Western European with euro (Latin-9)"},
    {"CP1251", "Windows Cyrillic"},
    {"KOI8-R", "Russian KOI8-R"},
    {"KOI8-U", "Ukrainian KOI8-U"},
    {"CP866", "DOS Cyrillic"},
    {"CP1253", "Windows Greek"},
    {"ISO-8859-7", "ISO Greek"},
    {"CP1254", "Windows Turkish"},
    {"ISO-8859-9", "ISO Turkish (Latin-5)"},
    {"CP1257", "Windows Baltic"},
    {"ISO-8859-13", "ISO Baltic (Latin-7)"},
    {"CP1255", "Windows Hebrew"},
    {"ISO-8859-8", "ISO Hebrew"},
    {"CP1256", "Windows Arabic"},
    {"ISO-8859-6", "ISO Arabic"},
    {"CP1258", "Windows Vietnamese"},
    {"CP874", "Windows Thai"},
    {"TIS-620", "Thai TIS-620"},
    {"ISO-8859-16", "ISO South-Eastern European (Romanian, Latin-10)"},
    {"ISO-8859-3", "ISO South European (Maltese, Esperanto)"},
    {"ISO-8859-4", "ISO North European (Latin-4)"},
    {"ISO-8859-10", "ISO Nordic (Latin-6)"},
    {"ISO-8859-14", "ISO Celtic (Latin-8)"},
    {"ARMSCII-8", "Armenian"},
    {"GEORGIAN-PS", "Georgian"},
    {"MACINTOSH", "Mac Roman (old Mac files)"},
    {"MACCENTRALEUROPE", "Mac Central European"},
    {"CP850", "DOS Western European"},
    {"GBK", "Chinese Simplified (GBK)"},
    {"GB18030", "Chinese Simplified (GB18030)"},
    {"GB2312", "Chinese Simplified (GB2312)"},
    {"CP936", "Chinese Simplified (Windows)"},
    {"EUC-CN", "Chinese Simplified (EUC-CN)"},
    {"HZ", "Chinese Simplified (HZ)"},
    {"ISO-2022-CN", "Chinese (ISO-2022-CN)"},
    {"ISO-2022-CN-EXT", "Chinese (ISO-2022-CN-EXT)"},
    {"BIG5", "Chinese Traditional (Big5)"},
    {"CP950", "Chinese Traditional (Windows)"},
    {"BIG5-HKSCS", "Chinese Traditional, Hong Kong"},
    {"BIG5-HKSCS:2004", "Chinese Traditional, Hong Kong 2004"},
    {"BIG5-HKSCS:2001", "Chinese Traditional, Hong Kong 2001"},
    {"BIG5-HKSCS:1999", "Chinese Traditional, Hong Kong 1999"},
    {"CP932", "Japanese (Windows)"},
    {"SHIFT_JIS", "Japanese (Shift JIS)"},
    {"EUC-JP", "Japanese (EUC-JP)"},
    {"CP949", "Korean (Windows)"},
    {"EUC-KR", "Korean (EUC-KR)"},
    {"JOHAB", "Korean (Johab)"},
    {"ISO-2022-KR", "Korean (ISO-2022-KR)"},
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
