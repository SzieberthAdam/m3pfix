#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "i18n.h"
#include "resources.h"

#define SETTINGS_FILE "m3pfix.settings"

const UiLanguage UI_LANGUAGES[UI_LANG_COUNT] = {
    {"zh_CN", "\xe7\xae\x80\xe4\xbd\x93\xe4\xb8\xad\xe6\x96\x87", "Chinese (Simplified)"},     /* 简体中文 */
    {"zh_TW", "\xe7\xb9\x81\xe9\xab\x94\xe4\xb8\xad\xe6\x96\x87", "Chinese (Traditional)"},    /* 繁體中文 */
    {"en", "English", "English"},
    {"ja", "\xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e", "Japanese"},                                /* 日本語 */
    {"ko", "\xed\x95\x9c\xea\xb5\xad\xec\x96\xb4", "Korean"},                                  /* 한국어 */
    {"fr", "Fran\xc3\xa7" "ais", "French"},
    {"de", "Deutsch", "German"},
    {"es", "Espa\xc3\xb1ol", "Spanish"},
    {"th", "\xe0\xb9\x84\xe0\xb8\x97\xe0\xb8\xa2", "Thai"},                                    /* ไทย */
    {"ru", "\xd0\xa0\xd1\x83\xd1\x81\xd1\x81\xd0\xba\xd0\xb8\xd0\xb9", "Russian"},             /* Русский */
    {"it", "Italiano", "Italian"},
    {"hu", "Magyar", "Hungarian"},  /* not in the player's own list: the Language page can put it into one of its places (F23) */
    /* the other languages the Language page can put on the player, by English name */
    {"sq", "Shqip", "Albanian"},
    {"be", "\xd0\x91\xd0\xb5\xd0\xbb\xd0\xb0\xd1\x80\xd1\x83\xd1\x81\xd0\xba\xd0\xb0\xd1\x8f", "Belarusian"},
    {"bg", "\xd0\x91\xd1\x8a\xd0\xbb\xd0\xb3\xd0\xb0\xd1\x80\xd1\x81\xd0\xba\xd0\xb8", "Bulgarian"},
    {"ca", "Catal\xc3\xa0", "Catalan"},
    {"hr", "Hrvatski", "Croatian"},
    {"cs", "\xc4\x8c" "e\xc5\xa1tina", "Czech"},
    {"da", "Dansk", "Danish"},
    {"nl", "Nederlands", "Dutch"},
    {"et", "Eesti", "Estonian"},
    {"fi", "Suomi", "Finnish"},
    {"gl", "Galego", "Galician"},
    {"el", "\xce\x95\xce\xbb\xce\xbb\xce\xb7\xce\xbd\xce\xb9\xce\xba\xce\xac", "Greek"},
    {"is", "\xc3\x8dslenska", "Icelandic"},
    {"id", "Bahasa Indonesia", "Indonesian"},
    {"lv", "Latvie\xc5\xa1u", "Latvian"},
    {"lt", "Lietuvi\xc5\xb3", "Lithuanian"},
    {"mk", "\xd0\x9c\xd0\xb0\xd0\xba\xd0\xb5\xd0\xb4\xd0\xbe\xd0\xbd\xd1\x81\xd0\xba\xd0\xb8", "Macedonian"},
    {"nb", "Norsk", "Norwegian"},
    {"pl", "Polski", "Polish"},
    {"pt", "Portugu\xc3\xaas", "Portuguese"},
    {"ro", "Rom\xc3\xa2n\xc4\x83", "Romanian"},
    {"sr", "Srpski", "Serbian"},
    {"sk", "Sloven\xc4\x8dina", "Slovak"},
    {"sl", "Sloven\xc5\xa1\xc4\x8dina", "Slovenian"},
    {"sv", "Svenska", "Swedish"},
    {"tr", "T\xc3\xbcrk\xc3\xa7" "e", "Turkish"},
    {"uk", "\xd0\xa3\xd0\xba\xd1\x80\xd0\xb0\xd1\x97\xd0\xbd\xd1\x81\xd1\x8c\xd0\xba\xd0\xb0", "Ukrainian"},
};
enum { ENGLISH = 2 };

static int current = ENGLISH;
static I18nPair *pairs;
static int pair_count;
static int *slots;       /* hash table of indexes into pairs, -1 = empty */
static int slot_count;
static char *all_text;

/* ---- the file format ---- */

/* one value after "en " or "tr ": \n and \\ unescaped */
static char *unescape(const char *s, size_t n)
{
    char *o = malloc(n + 1), *w = o;
    if (!o) return NULL;
    for (size_t i = 0; i < n; i++) {
        if (s[i] == '\\' && i + 1 < n && (s[i + 1] == 'n' || s[i + 1] == '\\')) {
            *w++ = s[i + 1] == 'n' ? '\n' : '\\';
            i++;
        } else *w++ = s[i];
    }
    *w = 0;
    return o;
}

void i18n_free_pairs(I18nPair *p, int count)
{
    if (!p) return;
    for (int i = 0; i < count; i++) {
        free(p[i].en);
        free(p[i].tr);
    }
    free(p);
}

I18nPair *i18n_parse(const char *text, int *count, char *err, int err_size)
{
    int cap = 64, n = 0, line_no = 0;
    I18nPair *p = calloc((size_t)cap, sizeof *p);
    if (!p) { snprintf(err, err_size, "out of memory"); return NULL; }
    const char *s = text;
    if ((unsigned char)s[0] == 0xef && (unsigned char)s[1] == 0xbb && (unsigned char)s[2] == 0xbf) s += 3; /* BOM */
    while (*s) {
        const char *e = strchr(s, '\n');
        size_t len = e ? (size_t)(e - s) : strlen(s);
        size_t l = len;
        if (l && s[l - 1] == '\r') l--;
        line_no++;
        if (l == 0 || s[0] == '#') {
            /* blank or comment */
        } else if (l >= 2 && !strncmp(s, "en", 2) && (l == 2 || s[2] == ' ')) {
            if (n == cap) {
                I18nPair *q = realloc(p, (size_t)(cap *= 2) * sizeof *p);
                if (!q) { i18n_free_pairs(p, n); snprintf(err, err_size, "out of memory"); return NULL; }
                p = q;
            }
            p[n].en = unescape(s + (l > 2 ? 3 : 2), l > 2 ? l - 3 : 0);
            p[n].tr = NULL;
            n++;
        } else if (l >= 2 && !strncmp(s, "tr", 2) && (l == 2 || s[2] == ' ')) {
            if (!n || p[n - 1].tr) {
                i18n_free_pairs(p, n);
                snprintf(err, err_size, "line %d: a 'tr' line without its 'en' line", line_no);
                return NULL;
            }
            p[n - 1].tr = unescape(s + (l > 2 ? 3 : 2), l > 2 ? l - 3 : 0);
        } else {
            i18n_free_pairs(p, n);
            snprintf(err, err_size, "line %d: a line must start with 'en ', 'tr ' or '#'", line_no);
            return NULL;
        }
        s += len + (e ? 1 : 0);
    }
    *count = n;
    return p;
}

/* ---- the table in use ---- */

static uint32_t hash(const char *s)
{
    uint32_t h = 2166136261u;
    for (; *s; s++) h = (h ^ (unsigned char)*s) * 16777619u;
    return h;
}

static void unload(void)
{
    i18n_free_pairs(pairs, pair_count);
    pairs = NULL;
    pair_count = 0;
    free(slots);
    slots = NULL;
    slot_count = 0;
    free(all_text);
    all_text = NULL;
}

static void load(int index)
{
    unload();
    current = index;
    if (index == ENGLISH) return;
    char name[64];
    snprintf(name, sizeof name, "m3pfix-lang-%s.txt", UI_LANGUAGES[index].code);
    size_t len;
    bool from_file;
    char *text = (char *)res_load(name, &len, &from_file);
    if (!text) return;
    char err[200];
    pairs = i18n_parse(text, &pair_count, err, sizeof err);
    free(text);
    if (!pairs) { pair_count = 0; return; }
    slot_count = 1;
    while (slot_count < 2 * pair_count + 1) slot_count *= 2;
    slots = malloc((size_t)slot_count * sizeof *slots);
    size_t total = 1;
    for (int i = 0; i < slot_count; i++) slots[i] = -1;
    for (int i = 0; i < pair_count; i++) {
        if (!pairs[i].tr || !pairs[i].tr[0]) continue;
        uint32_t k = hash(pairs[i].en) & (uint32_t)(slot_count - 1);
        while (slots[k] >= 0) k = (k + 1) & (uint32_t)(slot_count - 1);
        slots[k] = i;
        total += strlen(pairs[i].tr);
    }
    all_text = malloc(total);
    if (all_text) {
        char *w = all_text;
        for (int i = 0; i < pair_count; i++)
            if (pairs[i].tr && pairs[i].tr[0]) {
                size_t n = strlen(pairs[i].tr);
                memcpy(w, pairs[i].tr, n);
                w += n;
            }
        *w = 0;
    }
}

const char *T(const char *en)
{
    if (!slots || !en) return en;
    uint32_t k = hash(en) & (uint32_t)(slot_count - 1);
    while (slots[k] >= 0) {
        if (!strcmp(pairs[slots[k]].en, en)) return pairs[slots[k]].tr;
        k = (k + 1) & (uint32_t)(slot_count - 1);
    }
    return en;
}

const char *i18n_all_text(void) { return all_text ? all_text : ""; }
int i18n_current(void) { return current; }

/* ---- the choice ---- */

static void settings_path(char *out, int size)
{
    char dir[MAX_PATH];
    res_exe_dir(dir, sizeof dir);
    snprintf(out, size, "%s" SETTINGS_FILE, dir);
}

static int by_code(const char *code)
{
    for (int i = 0; i < UI_LANG_COUNT; i++)
        if (!_stricmp(UI_LANGUAGES[i].code, code)) return i;
    return -1;
}

static int windows_language(void)
{
    LANGID id = GetUserDefaultUILanguage();
    int sub = SUBLANGID(id);
    switch (PRIMARYLANGID(id)) {
    case LANG_CHINESE:
        return by_code(sub == SUBLANG_CHINESE_TRADITIONAL || sub == SUBLANG_CHINESE_HONGKONG ||
                       sub == SUBLANG_CHINESE_MACAU ? "zh_TW" : "zh_CN");
    case LANG_JAPANESE: return by_code("ja");
    case LANG_KOREAN: return by_code("ko");
    case LANG_FRENCH: return by_code("fr");
    case LANG_GERMAN: return by_code("de");
    case LANG_SPANISH: return by_code("es");
    case LANG_THAI: return by_code("th");
    case LANG_RUSSIAN: return by_code("ru");
    case LANG_ITALIAN: return by_code("it");
    case LANG_HUNGARIAN: return by_code("hu");
    case LANG_ALBANIAN: return by_code("sq");
    case LANG_BELARUSIAN: return by_code("be");
    case LANG_BULGARIAN: return by_code("bg");
    case LANG_CATALAN: return by_code("ca");
    case LANG_CZECH: return by_code("cs");
    case LANG_DANISH: return by_code("da");
    case LANG_DUTCH: return by_code("nl");
    case LANG_ESTONIAN: return by_code("et");
    case LANG_FINNISH: return by_code("fi");
    case LANG_GALICIAN: return by_code("gl");
    case LANG_GREEK: return by_code("el");
    case LANG_ICELANDIC: return by_code("is");
    case LANG_INDONESIAN: return by_code("id");
    case LANG_LATVIAN: return by_code("lv");
    case LANG_LITHUANIAN: return by_code("lt");
    case LANG_MACEDONIAN: return by_code("mk");
    case LANG_NORWEGIAN: return by_code("nb");
    case LANG_POLISH: return by_code("pl");
    case LANG_PORTUGUESE: return by_code("pt");
    case LANG_ROMANIAN: return by_code("ro");
    case LANG_SLOVAK: return by_code("sk");
    case LANG_SLOVENIAN: return by_code("sl");
    case LANG_SWEDISH: return by_code("sv");
    case LANG_TURKISH: return by_code("tr");
    case LANG_UKRAINIAN: return by_code("uk");
    case LANG_CROATIAN: /* also Serbian and Bosnian (the same primary language) */
        return by_code(sub == SUBLANG_CROATIAN_CROATIA || sub == SUBLANG_CROATIAN_BOSNIA_HERZEGOVINA_LATIN ? "hr" : "sr");
    default: return ENGLISH;
    }
}

void i18n_init(void)
{
    char path[MAX_PATH + 32], line[256];
    settings_path(path, sizeof path);
    int chosen = -1;
    FILE *f = fopen(path, "r");
    if (f) {
        while (fgets(line, sizeof line, f)) {
            line[strcspn(line, "\r\n")] = 0;
            if (!strncmp(line, "language=", 9)) chosen = by_code(line + 9);
        }
        fclose(f);
    }
    if (chosen < 0) chosen = windows_language();
    load(chosen < 0 ? ENGLISH : chosen);
}

bool i18n_set(int index, char *err, int err_size)
{
    if (index < 0 || index >= UI_LANG_COUNT) { snprintf(err, err_size, "unknown language"); return false; }
    load(index);
    /* keep every other line of the file; replace or add the language line */
    char path[MAX_PATH + 32], line[512];
    settings_path(path, sizeof path);
    char *keep = calloc(1, 1);
    size_t keep_len = 0;
    FILE *f = fopen(path, "r");
    if (f) {
        while (keep && fgets(line, sizeof line, f)) {
            if (!strncmp(line, "language=", 9)) continue;
            size_t n = strlen(line);
            char *k = realloc(keep, keep_len + n + 1);
            if (!k) break;
            keep = k;
            memcpy(keep + keep_len, line, n + 1);
            keep_len += n;
        }
        fclose(f);
    }
    f = fopen(path, "w");
    if (!f) {
        free(keep);
        snprintf(err, err_size, "cannot write %s", path);
        return false;
    }
    if (!keep_len) fprintf(f, "# m3pfix program settings: language=<code> is the language of the m3pfix window\n");
    else fputs(keep, f);
    if (keep_len && keep[keep_len - 1] != '\n') fputc('\n', f);
    fprintf(f, "language=%s\n", UI_LANGUAGES[index].code);
    free(keep);
    if (fclose(f) != 0) { snprintf(err, err_size, "error writing %s", path); return false; }
    return true;
}
