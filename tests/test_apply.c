/* Console driver for the write paths (same code as the GUI buttons).
 * Usage: test_apply table <preset index> | mod <N2|B2|B11b|F7|F8|F9|F10|B7|B8|B8b|B9|B4|F2> on|off | home <8 ids> | touch <tap> <button> <list>
 *        | adb on|off | reboot | clock | fwstore <zip> | fwget | fwcopy | fontcheck <file> | fontinstall | fontfactory | read
 * touch factory = touch 1 2 1 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "firmware.h"
#include "font.h"
#include "player_patch.h"

static void log_line(const char *s) { printf("%s\n", s); fflush(stdout); }

int main(int argc, char **argv)
{
    if (argc < 2) {
        printf("usage: test_apply table <preset> | mod <id> on|off | home <ids> | touch <tap> <button> <list> | "
               "adb on|off | reboot | read\n");
        return 2;
    }
    /* local only, no device */
    if (strcmp(argv[1], "fontcheck") == 0 && argc > 2) {
        FontInfo fi;
        return font_stage(argv[2], &fi, log_line) ? 0 : 1;
    }
    if (strcmp(argv[1], "fwstore") == 0 && argc > 2) return fw_store_zip(argv[2], log_line) ? 0 : 1;
    if (strcmp(argv[1], "fwget") == 0) return fw_download(log_line) ? 0 : 1;
    PlayerState st;
    if (!pp_connect(&st, log_line)) return 1;
    if (strcmp(argv[1], "fontinstall") == 0) return font_install(&st, log_line) ? 0 : 1;
    if (strcmp(argv[1], "fontfactory") == 0) return font_factory(&st, log_line) ? 0 : 1;
    if (strcmp(argv[1], "touch") == 0 && argc > 4) {
        /* touch <tap> <button> <list> [<fling>]; a missing fling keeps the player's value */
        PatchWanted w;
        pp_wanted_from_state(&st, &w);
        for (int i = 0; i < TOUCH_COUNT && 2 + i < argc; i++) w.touch[i] = atoi(argv[2 + i]);
        return pp_apply(&st, &w, log_line) ? 0 : 1;
    }
    if (strcmp(argv[1], "read") == 0) {
        for (int i = 0; i < CS_SLOTS; i++) printf("%2d %s\n", i + 1, st.device_table[i]);
        return 0;
    }
    if (strcmp(argv[1], "table") == 0 && argc > 2) {
        int p = atoi(argv[2]);
        if (p < 0 || p >= CS_PRESET_COUNT) return 2;
        PatchWanted w;
        pp_wanted_from_state(&st, &w);
        cs_apply_preset(w.table, p);
        printf("Preset: %s\n", CS_PRESETS[p].name);
        return pp_apply(&st, &w, log_line) ? 0 : 1;
    }
    if (strcmp(argv[1], "mod") == 0 && argc > 3) {
        /* test_apply mod <N2|B2|B11b|F7|F8|F9|F10|B7|B8|B8b|B9|B4|F2> on|off */
        PatchWanted w;
        pp_wanted_from_state(&st, &w);
        int m = -1;
        for (int i = 0; i < MOD_COUNT; i++)
            if (strcmp(argv[2], MODS[i].id) == 0) m = i;
        if (m < 0) return 2;
        w.mod_on[m] = strcmp(argv[3], "on") == 0;
        return pp_apply(&st, &w, log_line) ? 0 : 1;
    }
    if (strcmp(argv[1], "home") == 0 && argc > 2) {
        /* test_apply home 3,1,2,4,5,6,7,8   (factory: 1,2,3,4,5,6,7,8) */
        PatchWanted w;
        pp_wanted_from_state(&st, &w);
        const char *p = argv[2];
        for (int s = 0; s < HOME_SLOTS; s++) {
            w.home_order[s] = (unsigned char)atoi(p);
            p = strchr(p, ',');
            if (!p && s < HOME_SLOTS - 1) return 2;
            if (p) p++;
        }
        return pp_apply(&st, &w, log_line) ? 0 : 1;
    }
    if (strcmp(argv[1], "adb") == 0 && argc > 2)
        return pp_set_permanent_adb(&st, strcmp(argv[2], "on") == 0, log_line) ? 0 : 1;
    if (strcmp(argv[1], "reboot") == 0) return pp_reboot(log_line) ? 0 : 1;
    if (strcmp(argv[1], "clock") == 0) return pp_set_clock(&st, log_line) ? 0 : 1;
    if (strcmp(argv[1], "fwcopy") == 0) return fw_copy_to_player(log_line) ? 0 : 1;
    return 2;
}
