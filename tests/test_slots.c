/* The language list (F23, language.h): prints the shell script slots_set runs on the player for an assignment, so
 * that it can be tried on a copy of the language folders:
 *   test_slots <code of value 0> ... <code of value 10>     (eleven codes; "factory" for the factory list)
 * Also checks the rules (slots_valid) on a few assignments and exits 1 if one is judged wrongly. */
#include <stdio.h>
#include <string.h>
#include "language.h"

static int expect(const char *list, bool ok)
{
    LangSlots s;
    char buf[256], why[200];
    snprintf(buf, sizeof buf, "%s", list);
    int n = 0;
    for (char *t = strtok(buf, " "); t && n < SLOT_COUNT; t = strtok(NULL, " ")) snprintf(s[n++], sizeof s[0], "%s", t);
    bool v = n == SLOT_COUNT && slots_valid((const char (*)[8])s, why, sizeof why);
    if (v != ok) { fprintf(stderr, "FAIL: %s judged %s\n", list, v ? "valid" : why); return 1; }
    return 0;
}

int main(int argc, char **argv)
{
    int bad = expect("zh_CN zh_TW en fr de ja ko ru es th it", true) + expect("zh_TW zh_CN en hu de ja ko ru es th it", false) + expect("zh_CN zh_TW en hu de ko ja ru es th it", false)
            + expect("zh_CN zh_TW en hu fr ja ko it es de th", true)
            + expect("zh_CN zh_TW en fr de ja ko ru es th hu", true) + expect("zh_CN zh_TW hu fr de ja ko ru es th it", false)
            + expect("zh_CN zh_TW en en de ja ko ru es th it", false) + expect("hu zh_TW en fr de ja ko ru es th it", false)
            + expect("zh_CN zh_TW en fr de hu ko ru es th it", false) + expect("zh_CN zh_TW en fr fr ja ko ru es th it", false)
            + expect("zh_CN zh_TW en fr de ja ko ru es th xx", false);
    if (argc == 2 && !strcmp(argv[1], "eqtest")) { /* the factory list with EQ names: Rock and Classical swapped, Pop named */
        LangSlots s;
        slots_factory(s);
        EqSet e;
        eq_factory(&e);
        EqPreset t = e.preset[0];
        e.preset[0] = e.preset[1];
        e.preset[1] = t;
        snprintf(e.preset[3].name, sizeof e.preset[3].name, "Bass Boost");
        static char script[24576];
        slots_script((const char (*)[8])s, &e, script, sizeof script);
        fputs(script, stdout);
        return bad ? 1 : 0;
    }
    if (argc == 12 || (argc == 2 && !strcmp(argv[1], "factory"))) {
        LangSlots s;
        if (argc == 2) slots_factory(s);
        else for (int i = 0; i < SLOT_COUNT; i++) snprintf(s[i], sizeof s[i], "%s", argv[i + 1]);
        static char script[24576];
        slots_script((const char (*)[8])s, NULL, script, sizeof script);
        fputs(script, stdout);
    }
    if (bad) return 1;
    if (argc < 2) printf("slot rules ok\n");
    return 0;
}
