/* The window's language files (src/i18n.h): every file in resources/lang parses, and every translation keeps the
 * printf specifiers of its English text, in the same order (a wrong one would crash a snprintf).
 * Whether every text is translated is research/tools/dev/i18n_catalog.py --check. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "i18n.h"

/* the next printf specifier in s from *p: its conversion letter (with a length prefix as 'L'), 0 at the end */
static int next_spec(const char *s, size_t *p, char *spec, size_t spec_size)
{
    for (size_t i = *p; s[i]; i++) {
        if (s[i] != '%') continue;
        size_t j = i + 1;
        while (s[j] && strchr("-+ #0123456789.*", s[j])) j++;
        while (s[j] && strchr("hlzL", s[j])) j++;
        if (!s[j]) return 0;
        size_t n = j - i + 1 < spec_size - 1 ? j - i + 1 : spec_size - 1;
        memcpy(spec, s + i, n);
        spec[n] = 0;
        *p = j + 1;
        return s[j];
    }
    return 0;
}

static int same_specs(const char *en, const char *tr)
{
    size_t a = 0, b = 0;
    char sa[16], sb[16];
    for (;;) {
        int ca = next_spec(en, &a, sa, sizeof sa), cb = next_spec(tr, &b, sb, sizeof sb);
        if (ca != cb || (ca && strcmp(sa, sb))) return 0;
        if (!ca) return 1;
    }
}

int main(void)
{
    int failed = 0;
    for (int l = 0; l < UI_LANG_COUNT; l++) {
        if (!strcmp(UI_LANGUAGES[l].code, "en")) continue;
        char path[128];
        snprintf(path, sizeof path, "resources/lang/m3pfix-lang-%s.txt", UI_LANGUAGES[l].code);
        FILE *f = fopen(path, "rb");
        if (!f) { printf("FAIL: %s missing\n", path); failed++; continue; }
        fseek(f, 0, SEEK_END);
        long n = ftell(f);
        fseek(f, 0, SEEK_SET);
        char *text = calloc(1, (size_t)n + 1);
        if (!text || fread(text, 1, (size_t)n, f) != (size_t)n) { printf("FAIL: cannot read %s\n", path); failed++; fclose(f); free(text); continue; }
        fclose(f);
        char err[200];
        int count = 0, done = 0, bad = 0;
        I18nPair *p = i18n_parse(text, &count, err, sizeof err);
        free(text);
        if (!p) { printf("FAIL: %s: %s\n", path, err); failed++; continue; }
        for (int i = 0; i < count; i++) {
            if (!p[i].tr || !p[i].tr[0]) continue;
            done++;
            if (!same_specs(p[i].en, p[i].tr)) { printf("FAIL: %s: other specifiers in the translation of \"%.60s\"\n", path, p[i].en); bad++; }
        }
        failed += bad;
        printf("%s: %d texts, %d translated%s\n", UI_LANGUAGES[l].code, count, done, bad ? ", ERRORS" : "");
        i18n_free_pairs(p, count);
    }
    if (failed) { printf("%d FAILED\n", failed); return 1; }
    printf("all language files ok\n");
    return 0;
}
