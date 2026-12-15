#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "charsets.h"
#include "mods.h"
#include "settings.h"

void settings_default_path(char *path, int size)
{
    char dir[600];
    pp_data_dir(dir, sizeof dir, "settings");
    snprintf(path, size, "%s\\my-settings.txt", dir);
}

bool settings_save(const PatchWanted *w, const char *path, char *err, int err_size)
{
    FILE *f = fopen(path, "w");
    if (!f) { snprintf(err, err_size, "cannot write %s", path); return false; }
    fprintf(f, "# m3pfix settings for the FiiO M3 Pro (FW1.1.1). Edit with care; 'Load' checks every value.\n");
    fprintf(f, "codepages=");
    for (int i = 0; i < CS_SLOTS; i++) fprintf(f, "%s%s", i ? "," : "", w->table[i]);
    fprintf(f, "\nmods=");
    bool first = true;
    for (int m = 0; m < MOD_COUNT; m++)
        if (w->mod_on[m]) { fprintf(f, "%s%s", first ? "" : ",", MODS[m].id); first = false; }
    fprintf(f, "\ntouch=");
    for (int i = 0; i < TOUCH_COUNT; i++) fprintf(f, "%s%d", i ? "," : "", w->touch[i]);
    fprintf(f, "\nhome=");
    for (int s = 0; s < HOME_SLOTS; s++) fprintf(f, "%s%d", s ? "," : "", w->home_order[s]);
    fprintf(f, "\n");
    bool ok = fclose(f) == 0;
    if (!ok) snprintf(err, err_size, "error writing %s", path);
    return ok;
}

/* split s at commas into at most n tokens (s is modified); returns the count */
static int split(char *s, char **tok, int n)
{
    int k = 0;
    for (char *p = strtok(s, ","); p && k < n + 1; p = strtok(NULL, ",")) {
        while (*p == ' ') p++;
        char *e = p + strlen(p);
        while (e > p && (e[-1] == ' ' || e[-1] == '\r')) *--e = 0;
        if (k < n) tok[k] = p;
        k++;
    }
    return k;
}

bool settings_load(PatchWanted *w, const char *path, char *err, int err_size)
{
    FILE *f = fopen(path, "r");
    if (!f) { snprintf(err, err_size, "cannot open %s", path); return false; }
    PatchWanted n = *w;
    bool have_cp = false, have_mods = false, have_touch = false, have_home = false, ok = true;
    char line[2048];
    while (ok && fgets(line, sizeof line, f)) {
        line[strcspn(line, "\r\n")] = 0;
        if (!line[0] || line[0] == '#') continue;
        char *eq = strchr(line, '=');
        if (!eq) { snprintf(err, err_size, "bad line: %.60s", line); ok = false; break; }
        *eq = 0;
        char *key = line, *val = eq + 1, *tok[64];
        if (strcmp(key, "codepages") == 0) {
            int k = split(val, tok, 64);
            if (k != CS_SLOTS) { snprintf(err, err_size, "codepages: %d entries, need %d", k, CS_SLOTS); ok = false; break; }
            for (int i = 0; i < CS_SLOTS; i++) {
                if (strlen(tok[i]) > CS_NAME_MAX || !cs_name_valid(tok[i])) {
                    snprintf(err, err_size, "codepages: unknown name '%s'", tok[i]); ok = false; break;
                }
                memset(n.table[i], 0, CS_SLOT_SIZE);
                strcpy(n.table[i], tok[i]);
            }
            have_cp = true;
        } else if (strcmp(key, "mods") == 0) {
            memset(n.mod_on, 0, sizeof n.mod_on);
            int k = val[0] ? split(val, tok, 64) : 0;
            for (int i = 0; i < k && ok; i++) {
                int m = -1;
                for (int j = 0; j < MOD_COUNT; j++)
                    if (strcmp(tok[i], MODS[j].id) == 0) m = j;
                if (m < 0) { snprintf(err, err_size, "mods: unknown id '%s'", tok[i]); ok = false; }
                else n.mod_on[m] = true;
            }
            have_mods = true;
        } else if (strcmp(key, "touch") == 0) {
            int k = split(val, tok, 64);
            if (k != TOUCH_COUNT) { snprintf(err, err_size, "touch: %d values, need %d", k, TOUCH_COUNT); ok = false; break; }
            for (int i = 0; i < k; i++) n.touch[i] = atoi(tok[i]);
            if (!touch_valid(n.touch)) { snprintf(err, err_size, "touch: a value is out of range"); ok = false; }
            have_touch = true;
        } else if (strcmp(key, "home") == 0) {
            int k = split(val, tok, 64);
            if (k != HOME_SLOTS) { snprintf(err, err_size, "home: %d values, need %d", k, HOME_SLOTS); ok = false; break; }
            for (int s = 0; s < HOME_SLOTS; s++) n.home_order[s] = (unsigned char)atoi(tok[s]);
            if (!home_valid(n.home_order)) {
                snprintf(err, err_size, "home: not a valid order (each item at most once, Settings kept)");
                ok = false;
            }
            have_home = true;
        } else {
            snprintf(err, err_size, "unknown setting '%s'", key);
            ok = false;
        }
    }
    fclose(f);
    if (ok && !(have_cp && have_mods && have_touch && have_home)) {
        snprintf(err, err_size, "the file misses a line (codepages, mods, touch and home are all needed)");
        ok = false;
    }
    if (ok) *w = n;
    return ok;
}
