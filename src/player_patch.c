#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "device.h"
#include "md5.h"
#include "player_patch.h"
#include "resources.h"
#include "i18n.h"
#include "language.h"

#define ADB_SCRIPT "/etc/init.d/S89m3pfix_adb"
/* the same script under the name used before m3pfix got its name; replaced on install */

/* Runs before the factory S90adb. rcS starts every init script as its own process, so even a
 * failure here cannot stop the boot. It only repeats what the player's own ADB switch does.
 * The watcher (research/investigations/N2.md, "Proposed fix" 2) turns ADB-only USB back on when the player has
 * switched the gadget off (leaving the USB screen, unplugging, the Bluetooth receiver window), so ADB
 * works while the player is in normal use. It acts only after `enable` has read 0 for 3 seconds in a
 * row; the player's own switch sequences take milliseconds.
 * The crash keeper saves the end of the logs whenever player_daemon restarts the player (B6). */
static const char *ADB_BOOT_SCRIPT =
    "#!/bin/sh\n"
    "# Installed by m3pfix: turn USB ADB on at every boot, and again whenever the player switches USB off.\n"
    "# To undo, delete this file (or use m3pfix). The factory scripts are unchanged.\n"
    "case \"$1\" in\n"
    "  start)\n"
    "    G=/sys/class/android_usb/android0\n"
    "    [ -d $G ] || exit 0\n"
    "    adb_on() {\n"
    "        echo 0 > $G/enable\n"
    "        echo 18d1 > $G/idVendor\n"
    "        echo d002 > $G/idProduct\n"
    "        echo adb > $G/functions\n"
    "        echo 1 > $G/enable\n"
    "    }\n"
    "    adb_on\n"
    "    # font guard (F13): a custom font from m3pfix is proven once the player has run on it for a minute\n"
    "    # (the crash keeper then deletes $B). Until then: a missing or damaged font file, a fourth boot, or a\n"
    "    # third player restart puts the factory font back. This part runs before S90adb starts the player.\n"
    "    CF=/etc/MiniGUI.cfg\n"
    "    FF=/usr/share/minigui/res/font/msyh.ttf\n"
    "    U=/data/m3pfix_font.ttf\n"
    "    B=/data/m3pfix_font.boots\n"
    "    font_factory() {\n"
    "        sed -i \"s|^fontfile0=.*|fontfile0=$FF|\" $CF\n"
    "        rm -f $B\n"
    "        sync\n"
    "    }\n"
    "    if grep -q \"^fontfile0=$U\" $CF; then\n"
    "        if [ \"$(md5sum $U 2>/dev/null | cut -d' ' -f1)\" != \"$(cat $U.md5 2>/dev/null)\" ]; then\n"
    "            font_factory\n"
    "        elif [ -f $B ]; then\n"
    "            b=$(($(cat $B) + 1))\n"
    "            if [ $b -gt 3 ]; then font_factory; else echo $b > $B; sync; fi\n"
    "        fi\n"
    "    fi\n"
    "    (\n"
    "        n=0\n"
    "        while sleep 1; do\n"
    "            if [ \"$(cat $G/enable)\" = \"0\" ]; then\n"
    "                n=$((n + 1))\n"
    "                [ $n -ge 3 ] && { adb_on; n=0; }\n"
    "            else\n"
    "                n=0\n"
    "            fi\n"
    "        done\n"
    "    ) </dev/null >/dev/null 2>&1 &\n"
    "    # crash keeper (research/investigations/B6.md): when player_daemon restarts the player, keep the\n"
    "    # end of the logs from that moment; the 5 newest sets stay in /data/userfs/m3pfix_crash\n"
    "    (\n"
    "        C=/data/userfs/m3pfix_crash\n"
    "        last=\n"
    "        same=0\n"
    "        r=0\n"
    "        while sleep 5; do\n"
    "            p=$(pidof player)\n"
    "            if [ -n \"$p\" ] && [ \"$p\" = \"$last\" ]; then\n"
    "                same=$((same + 1))\n"
    "                [ $same -eq 12 ] && [ -f $B ] && { rm -f $B; sync; }\n"
    "            fi\n"
    "            if [ -n \"$last\" ] && [ -n \"$p\" ] && [ \"$p\" != \"$last\" ]; then\n"
    "                same=0\n"
    "                r=$((r + 1))\n"
    "                [ $r -ge 3 ] && [ -f $B ] && font_factory\n"
    "                # B13: the clock restarts from 2020 at every boot, so the sets are ordered by a\n"
    "                # sequence number, not by date; sets named by date only (before B13) count as oldest\n"
    "                mkdir -p $C\n"
    "                q=$(cat $C/.seq 2>/dev/null)\n"
    "                case \"$q\" in ''|*[!0-9]*) q=0 ;; esac\n"
    "                q=$((q + 1))\n"
    "                echo $q > $C/.seq\n"
    "                d=$C/$(printf %06d $q)-$(date +%Y%m%d-%H%M%S)-$p\n"
    "                mkdir -p $d\n"
    "                cat /data/userfs/app.log.1 /data/userfs/app.log 2>/dev/null | tail -n 400 > $d/app.log\n"
    "                tail -c 65536 /data/kernel.log > $d/kernel.log\n"
    "                dmesg > $d/dmesg.txt\n"
    "                n=0\n"
    "                for x in $(ls -1dr $C/[0-9][0-9][0-9][0-9][0-9][0-9]-* 2>/dev/null) \\\n"
    "                         $(ls -1dr $C/[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9]* 2>/dev/null); do\n"
    "                    n=$((n + 1))\n"
    "                    [ $n -gt 5 ] && rm -rf $x\n"
    "                done\n"
    "                sync\n"
    "            fi\n"
    "            [ -n \"$p\" ] && last=$p\n"
    "        done\n"
    "    ) </dev/null >/dev/null 2>&1 &\n"
    "    ;;\n"
    "esac\n"
    "exit 0\n";

static unsigned char *g_player; /* the player file as read from the device */
static size_t g_player_len;

static void logf_(LogFn log, const char *fmt, ...)
{
    char line[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    log(line);
}

void pp_data_dir(char *out, int size, const char *sub)
{
    char exe[MAX_PATH];
    GetModuleFileNameA(NULL, exe, MAX_PATH);
    char *slash = strrchr(exe, '\\');
    if (slash) slash[1] = 0;
    char base[MAX_PATH + 32];
    snprintf(base, sizeof base, "%sm3pfix-data", exe);
    CreateDirectoryA(base, NULL);
    snprintf(out, size, "%s\\%s", base, sub);
    CreateDirectoryA(out, NULL);
}

static bool table_is_factory(const CsTable t)
{
    CsTable fac;
    cs_factory(fac);
    unsigned char a[CS_TABLE_BYTES], b[CS_TABLE_BYTES];
    cs_to_bytes(t, a);
    cs_to_bytes(fac, b);
    return memcmp(a, b, CS_TABLE_BYTES) == 0;
}

/* md5 of the player with every patch region zeroed: identifies FW1.1.1 whatever m3pfix wrote */
static void player_md5_masked(char out[33])
{
    unsigned char *copy = malloc(g_player_len);
    memcpy(copy, g_player, g_player_len);
    mask_patch_regions(copy);
    md5_hex(copy, g_player_len, out);
    free(copy);
}

/* Read the code patch, the mods and the home order out of g_player; false on unknown bytes. */
static void read_customs(PlayerState *st);

/* g_player with the Slider block's words as F9 and F24 write them (mod_state and marquee_read know those); free it */
static unsigned char *player_normalized(void)
{
    unsigned char *n = malloc(g_player_len);
    memcpy(n, g_player, g_player_len);
    slider_normalize(n);
    return n;
}

static bool state_from_image(PlayerState *st)
{
    const unsigned char *code = g_player + CODE_FILE_OFFSET;
    if (memcmp(code, CODE_ORIG, CODE_BYTES) != 0 && memcmp(code, CODE_NEW, CODE_BYTES) != 0) return false;
    st->code_patched = memcmp(code, CODE_NEW, CODE_BYTES) == 0;
    int sl = slider_read(g_player);
    if (sl < 0) return false;
    unsigned char *norm = player_normalized();
    for (int m = 0; m < MOD_COUNT; m++) {
        int s = mod_state(norm, m);
        if (s < 0) { free(norm); return false; }
        st->mod_on[m] = s >= 1;
        st->mod_old[m] = s == 2;
    }
    /* the presets' curves come from the program; their names and Custom 1-3 are read apart (they stay) */
    EqSet keep = st->eq;
    eq_factory(&st->eq);
    if (st->eq_names_known)
        for (int p = 0; p < EQ_PRESETS; p++) {
            memcpy(st->eq.preset[p].key, keep.preset[p].key, sizeof keep.preset[p].key);
            memcpy(st->eq.preset[p].name, keep.preset[p].name, sizeof keep.preset[p].name);
        }
    memcpy(st->eq.custom, keep.custom, sizeof keep.custom);
    eq_read(g_player, &st->eq);
    bool f9 = st->mod_on[MOD_BARMARKS];
    st->barhl_off = f9 && (sl & SL_NOHL);
    st->bar_off = f9 && (sl & SL_NOBAR);
    st->slider_off = f9 && (sl & SL_NOSLIDER);
    st->slider_old = f9 && (sl & SL_OLD);
    st->marquee = marquee_read(norm);
    free(norm);
    st->marquee_old = st->marquee >= 0 && (st->marquee & MARQUEE_OLD);
    if (st->marquee >= 0) st->marquee &= MARQUEE_ALL;
    bool hold_old;
    st->hold = hold_read(g_player, &hold_old);
    st->slider_old |= hold_old;
    if (st->hold > 0 && !f9) st->hold = -1;
    int scroff = scroff_read(g_player, st->scroff);
    st->scroff_old = scroff == 2;
    return home_read(g_player, st->home_order) && touch_read(g_player, st->touch) && st->marquee >= 0 &&
           dt_read(g_player, &st->dt) && (st->lockui = lockui_read(g_player)) >= 0 && scroff >= 0 && st->hold >= 0;
}

void pp_wanted_from_state(const PlayerState *st, PatchWanted *w)
{
    memcpy(w->table, st->device_table, sizeof(CsTable));
    memcpy(w->mod_on, st->mod_on, sizeof w->mod_on);
    memcpy(w->home_order, st->home_order, sizeof w->home_order);
    memcpy(w->touch, st->touch, sizeof w->touch);
    w->marquee = st->marquee;
    w->dt = st->dt;
    w->lockui = st->lockui;
    w->barhl_off = st->barhl_off;
    w->bar_off = st->bar_off;
    w->slider_off = st->slider_off;
    w->hold = st->hold;
    memcpy(w->scroff, st->scroff, sizeof w->scroff);
    w->eq = st->eq;
}

bool pp_connect(PlayerState *st, LogFn log)
{
    char err[512], out[4096];
    int rc;
    memset(st, 0, sizeof *st);
    free(g_player);
    g_player = NULL;

    if (!dev_init(err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    if (!dev_shell("id", out, sizeof out, &rc, err, sizeof err)) {
        logf_(log, "ERROR: no device. Enable ADB on the player (Settings > About, tap the SD card row 10 times) "
                   "and connect the cable. (%s)", err);
        return false;
    }
    if (!strstr(out, "uid=0")) { logf_(log, "ERROR: the ADB shell is not root: %s", out); return false; }
    st->connected = true;
    st->firmware_unknown = false;
    logf_(log, "Device connected (%s), root shell OK.", dev_backend_name());
    pp_read_clock(st);
    if (dev_shell("test -f " ADB_SCRIPT " && echo PERM",
                  out, sizeof out, &rc, err, sizeof err))
        st->adb_permanent = strstr(out, "PERM") != NULL;
    if (st->adb_permanent) {
        char h[33], sum[256];
        md5_hex(ADB_BOOT_SCRIPT, strlen(ADB_BOOT_SCRIPT), h);
        st->adb_outdated = !dev_shell("md5sum " ADB_SCRIPT, sum, sizeof sum, &rc, err, sizeof err) || !strstr(sum, h);
        if (rc == 0 && strlen(sum) >= 32 && strspn(sum, "0123456789abcdef") == 32) memcpy(st->adb_md5, sum, 32), st->adb_md5[32] = 0;
    }
    logf_(log, "Permanent ADB is %s.", !st->adb_permanent ? "off"
               : st->adb_outdated ? "ON, with a different boot script (switch it off and on to replace it)" : "ON");
    if (dev_shell("grep -q '^fontfile0=/data/m3pfix_font.ttf' /etc/MiniGUI.cfg && echo CUSTOM; "
                  "test -f /data/m3pfix_font.boots && echo TRIAL", out + 2048, 512, &rc, err, sizeof err)) {
        st->font_custom = strstr(out + 2048, "CUSTOM") != NULL;
        st->font_trial = st->font_custom && strstr(out + 2048, "TRIAL") != NULL;
        logf_(log, "Font: %s.", !st->font_custom ? "factory" : st->font_trial ? "custom (not yet proven: on trial)" : "custom");
    }

    log("Reading " PLAYER_PATH " (8 MB, a few seconds)...");
    if (!dev_pull(PLAYER_PATH, &g_player, &g_player_len, err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    char full[33], masked[33];
    md5_hex(g_player, g_player_len, full);
    if (g_player_len != PLAYER_SIZE) {
        logf_(log, "ERROR: unexpected player size %zu (FW1.1.1 has %u). Wrong firmware version, nothing will be changed.",
              g_player_len, PLAYER_SIZE);
        return false;
    }
    player_md5_masked(masked);
    if (strcmp(masked, PLAYER_MD5_MASKED) != 0) {
        logf_(log, "ERROR: the player program is not the known FW1.1.1 build (md5 %s). Nothing will be changed.", full);
        st->firmware_unknown = true;
        return false;
    }
    if (!state_from_image(st)) {
        /* the FW1.1.1 build, but a change m3pfix wrote is in a form this m3pfix does not know */
        unsigned char o[HOME_SLOTS];
        int t[TOUCH_COUNT];
        DtFormat d;
        unsigned char *norm = player_normalized();
        bool hold_old;
        const char *what = slider_read(g_player) < 0 || hold_read(g_player, &hold_old) < 0 ? "letter bar and slider (F9)"
                         : !home_read(g_player, o) ? "home screen order (F3, F26)" : !touch_read(g_player, t) ? "touch limits"
                         : marquee_read(norm) < 0 ? "scrolling text (F24)" : !dt_read(g_player, &d) ? "date and time (F25)"
                         : lockui_read(g_player) < 0 ? "lock screen (F27)"
                         : scroff_read(g_player, t) < 0 ? "screen-off time (F30)" : "a switch";
        for (int m = 0; m < MOD_COUNT && !strcmp(what, "a switch"); m++)
            if (mod_state(norm, m) < 0) what = MODS[m].id;
        free(norm);
        logf_(log, "ERROR: the player program is FW1.1.1, but its %s is in a form this m3pfix does not know (md5 %s). "
                   "Nothing will be changed.", what, full);
        st->firmware_unknown = true;
        return false;
    }
    st->firmware_ok = true;
    if (!cs_from_bytes(g_player + CS_TABLE_FILE_OFFSET, st->device_table)) {
        log("ERROR: the code page table on the device is damaged. Use 'Factory setting' and apply to repair it.");
        cs_factory(st->device_table);
        st->table_factory = false;
    } else {
        st->table_factory = table_is_factory(st->device_table);
    }
    logf_(log, "Firmware FW1.1.1 recognised; code page table is %s.", st->table_factory ? "the factory one" : "modified");
    for (int m = 0; m < MOD_COUNT; m++)
        logf_(log, "%s, %s: %s.", MODS[m].id, MODS[m].title,
              st->mod_old[m] ? "ON, an older version (the next write updates it)" : st->mod_on[m] ? "ON" : "off");
    logf_(log, "Home screen order: %s.", home_is_factory(st->home_order) ? "factory" : "changed");
    logf_(log, "Touch limits: tap %d px, buttons %d px, list scroll %d px, file browser rows %d (%s).", st->touch[TOUCH_TAP],
          st->touch[TOUCH_BUTTON], st->touch[TOUCH_LIST], st->touch[TOUCH_FLING],
          touch_is_factory(st->touch) ? "factory" : "changed");
    logf_(log, "F24 scrolling texts: %s%s%s%s%s.", st->marquee ? "" : "off",
          st->marquee & MARQUEE_NOWPLAYING ? " Now Playing" : "", st->marquee & MARQUEE_SONGINFO ? " Song info" : "",
          st->marquee & MARQUEE_FILES ? " file browser" : "", st->marquee & MARQUEE_OTHER ? " everywhere else" : "");
    read_customs(st);
    {
        EqSet f;
        eq_factory(&f);
        logf_(log, "EQ presets: %s; Custom 1-3: %s.", eq_curves_equal(&st->eq, &f) ? "factory" : "changed",
              eq_customs_equal(&st->eq, &f) ? "flat" : "set");
    }

    char dir[MAX_PATH];
    pp_data_dir(dir, sizeof dir, "backups");
    snprintf(st->backup_path, sizeof st->backup_path, "%s\\player-%s.bin", dir, full);
    if (GetFileAttributesA(st->backup_path) == INVALID_FILE_ATTRIBUTES) {
        FILE *f = fopen(st->backup_path, "wb");
        if (!f || fwrite(g_player, 1, g_player_len, f) != g_player_len) {
            if (f) fclose(f);
            logf_(log, "ERROR: cannot write backup %s", st->backup_path);
            return false;
        }
        fclose(f);
        logf_(log, "Backup saved: %s", st->backup_path);
    } else {
        logf_(log, "Backup already present: %s", st->backup_path);
    }
    return true;
}

/* Byte ranges where two images differ; ranges closer than 16 bytes are merged. */
#define MAX_REGIONS 64
typedef struct { size_t off, len; } Region;

static int diff_regions(const unsigned char *a, const unsigned char *b, size_t n, Region *r)
{
    int k = 0;
    for (size_t i = 0; i < n; i++) {
        if (a[i] == b[i]) continue;
        if (k && i - (r[k - 1].off + r[k - 1].len) < 16) {
            r[k - 1].len = i + 1 - r[k - 1].off;
        } else {
            if (k == MAX_REGIONS) return -1;
            r[k].off = i;
            r[k].len = 1;
            k++;
        }
    }
    return k;
}

/* The script gets: <new blob md5> <old blob md5> <current file md5> <expected new file md5>.
 * The blobs hold the new and the old bytes of every region back to back. Nothing is written unless
 * both uploads and the current file are exactly as expected; if the result does not verify, the old
 * bytes are written back at once and verified. */
static const char *APPLY_HEAD =
    "#!/bin/sh\n"
    "# m3pfix: write changed byte ranges into the player program.\n"
    "F=" PLAYER_PATH "\n"
    "N=/tmp/m3pfix_new.bin\n"
    "O=/tmp/m3pfix_old.bin\n"
    "[ \"$(md5sum $N | cut -d' ' -f1)\" = \"$1\" ] || { echo 'ERR upload damaged (new bytes)'; exit 1; }\n"
    "[ \"$(md5sum $O | cut -d' ' -f1)\" = \"$2\" ] || { echo 'ERR upload damaged (old bytes)'; exit 1; }\n"
    "[ \"$(md5sum $F | cut -d' ' -f1)\" = \"$3\" ] || { echo 'ERR player changed since it was read; read the device again'; exit 1; }\n"
    "killall player_daemon 2>/dev/null\n"
    "killall player 2>/dev/null\n"
    "i=0\n"
    "while pidof player >/dev/null && [ $i -lt 5 ]; do sleep 1; i=$((i+1)); done\n"
    "# the player catches SIGTERM and keeps running: flush the disks, then stop it hard\n"
    "if pidof player >/dev/null; then sync; killall -9 player 2>/dev/null; fi\n"
    "i=0\n"
    "while pidof player >/dev/null && [ $i -lt 10 ]; do sleep 1; i=$((i+1)); done\n"
    "pidof player >/dev/null && { echo 'ERR player did not stop; nothing written'; exit 1; }\n";

static void append(char *buf, size_t size, const char *fmt, ...)
{
    size_t used = strlen(buf);
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf + used, size - used, fmt, ap);
    va_end(ap);
}

static void append_writes(char *buf, size_t size, const char *blob, const Region *r, int k)
{
    size_t pos = 0;
    for (int i = 0; i < k; i++) {
        append(buf, size, "dd if=%s of=$F bs=1 skip=%zu seek=%zu count=%zu conv=notrunc 2>/dev/null\n", blob, pos,
               r[i].off, r[i].len);
        pos += r[i].len;
    }
}

/* B15: the placeholder picture the patched player shows for a skipped, too large embedded cover. It is a file, so
 * it is put on the player (or removed) next to the byte changes; the path is the one in the B15 code
 * (research/work/B15/patch.json, "placeholder"). A missing file only makes the player show its default cover. */
#define COVER_NOTE_PATH "/usr/project/res/m3pfix_cover_too_large.png"
#define COVER_NOTE_RES "m3pfix-cover-too-large.png"

/* A picture of m3pfix's on the player: put it there (unless the same file is there) when on, remove it when off. */
static bool sync_res_file(bool on, const char *path, const char *res, const char *what, LogFn log)
{
    char err[512], out[1024], cmd[1400], h[33];
    int rc;
    if (!on) {
        snprintf(cmd, sizeof cmd, "[ -e %s ] && rm -f %s && sync && echo REMOVED; true", path, path);
        if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err)) { logf_(log, "WARNING: %s", err); return true; }
        if (strstr(out, "REMOVED")) logf_(log, "%s removed from the player.", what);
        return true;
    }
    size_t n = 0;
    unsigned char *png = res_load(res, &n, NULL);
    if (!png) { logf_(log, "ERROR: %s (%s) is missing from m3pfix (nothing was written).", what, res); return false; }
    md5_hex(png, n, h);
    snprintf(cmd, sizeof cmd, "[ \"$(md5sum %s 2>/dev/null | cut -d' ' -f1)\" = %s ] && echo SAME", path, h);
    if (dev_shell(cmd, out, sizeof out, &rc, err, sizeof err) && strstr(out, "SAME")) { free(png); return true; }
    bool pushed = dev_push(png, n, "/tmp/m3pfix_res.png", err, sizeof err);
    free(png);
    if (!pushed) { logf_(log, "ERROR: %s (nothing was written)", err); return false; }
    snprintf(cmd, sizeof cmd,
             "[ \"$(md5sum /tmp/m3pfix_res.png | cut -d' ' -f1)\" = %s ] || { echo 'ERR upload damaged'; exit 1; }; "
             "cp /tmp/m3pfix_res.png %s.new && sync && mv %s.new %s && sync && "
             "[ \"$(md5sum %s | cut -d' ' -f1)\" = %s ] && echo DONE; rm -f /tmp/m3pfix_res.png %s.new",
             h, path, path, path, path, h, path);
    if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err) || !strstr(out, "DONE")) {
        logf_(log, "ERROR: could not put %s on the player: %s%s (nothing else was written)", what, out, err);
        return false;
    }
    logf_(log, "%s is on the player (%s).", what, path);
    return true;
}

static bool sync_cover_note(bool on, LogFn log)
{
    return sync_res_file(on, COVER_NOTE_PATH, COVER_NOTE_RES, "B15's placeholder cover", log);
}

/* F26: the title of the instant lock screen in each of the player's 11 language places, from m3pfix's own
 * translations of "Lock screen" (resources/lang/m3pfix-lang-<code>.txt; English for a language without one) */
static void lock_titles(const PlayerState *st, char titles[LOCK_PLACES][LOCK_TITLE_BYTES])
{
    LangSlots fac;
    slots_factory(fac);
    for (int k = 0; k < LOCK_PLACES; k++) {
        const char *code = st->lang_slots_known ? st->lang_slots[k] : fac[k];
        snprintf(titles[k], LOCK_TITLE_BYTES, "%s", "Lock screen");
        char name[128];
        snprintf(name, sizeof name, "m3pfix-lang-%s.txt", code);
        size_t n = 0;
        char *t = (char *)res_load(name, &n, NULL); /* with a NUL after it */
        if (!t) continue;
        int count = 0;
        char err[200];
        I18nPair *p = i18n_parse(t, &count, err, sizeof err);
        for (int i = 0; p && i < count; i++)
            if (!strcmp(p[i].en, "Lock screen") && p[i].tr && p[i].tr[0] && strlen(p[i].tr) < LOCK_TITLE_BYTES)
                snprintf(titles[k], LOCK_TITLE_BYTES, "%s", p[i].tr);
        if (p) i18n_free_pairs(p, count);
        free(t);
    }
}

/* F4: Custom 1-3, the files the player's own EQ editor writes (cwd /); a missing file is a flat curve */
static void read_customs(PlayerState *st)
{
    char err[300], path[32];
    for (int c = 0; c < EQ_CUSTOMS; c++) {
        unsigned char *d = NULL;
        size_t n = 0;
        snprintf(path, sizeof path, "/eq_custom_%d.txt", c + 1);
        if (dev_pull(path, &d, &n, err, sizeof err)) eq_custom_from_bytes(&st->eq, c, d, (int)n);
        else eq_custom_from_bytes(&st->eq, c, NULL, 0);
        free(d);
    }
}

bool pp_write_customs(PlayerState *st, const EqSet *eq, LogFn log)
{
    char err[512], cmd[512], h[33], path[40];
    static char out[1024];
    int rc;
    for (int c = 0; c < EQ_CUSTOMS; c++) {
        if (!memcmp(eq->custom[c], st->eq.custom[c], sizeof eq->custom[c])) continue;
        unsigned char b[40];
        eq_custom_bytes(eq, c, b);
        md5_hex(b, sizeof b, h);
        snprintf(path, sizeof path, "/eq_custom_%d.txt", c + 1);
        if (!dev_push(b, sizeof b, "/tmp/m3pfix_eq.bin", err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
        snprintf(cmd, sizeof cmd,
                 "[ \"$(md5sum /tmp/m3pfix_eq.bin | cut -d' ' -f1)\" = %s ] && cp /tmp/m3pfix_eq.bin %s.new && sync && "
                 "mv %s.new %s && sync && [ \"$(md5sum %s | cut -d' ' -f1)\" = %s ] && echo DONE; rm -f /tmp/m3pfix_eq.bin",
                 h, path, path, path, path, h);
        if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err) || !strstr(out, "DONE")) {
            logf_(log, "ERROR: Custom %d was not written: %s%s", c + 1, out, err);
            return false;
        }
        memcpy(st->eq.custom[c], eq->custom[c], sizeof eq->custom[c]);
        logf_(log, "Custom %d written.", c + 1);
    }
    return true;
}

bool pp_apply(PlayerState *st, const PatchWanted *w, LogFn log)
{
    char err[512], why[256];
    static char out[8192];
    int rc;
    if (!st->firmware_ok || !g_player) { log("ERROR: read the device first."); return false; }
    if (cs_validate(w->table, why, sizeof why) >= 0) { logf_(log, "ERROR: %s", why); return false; }
    if (!home_valid(w->home_order)) { log("ERROR: the home screen order is not valid."); return false; }
    if (!touch_valid(w->touch)) { log("ERROR: a touch limit is out of range."); return false; }
    if (w->marquee < 0 || w->marquee > MARQUEE_ALL) { log("ERROR: the scrolling text setting is out of range."); return false; }
    if (!eq_valid(&w->eq, why, sizeof why)) { logf_(log, "ERROR: %s.", why); return false; }

    /* second safety net: ask the device's own libiconv about every name */
    char cmd[4096] = "for n in";
    for (int i = 0; i < CS_SLOTS; i++) {
        strncat(cmd, " '", sizeof cmd - strlen(cmd) - 1);
        strncat(cmd, w->table[i], sizeof cmd - strlen(cmd) - 1);
        strncat(cmd, "'", sizeof cmd - strlen(cmd) - 1);
    }
    strncat(cmd, "; do LD_PRELOAD=/usr/lib/preloadable_libiconv.so iconv -f \"$n\" -t UTF-8 </dev/null >/dev/null 2>&1"
                 " || echo \"BAD:$n\"; done", sizeof cmd - strlen(cmd) - 1);
    if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    if (strstr(out, "BAD:")) { logf_(log, "ERROR: the device rejected an encoding name: %s", out); return false; }
    log("All encoding names accepted by the device.");
    if (!sync_cover_note(w->mod_on[MOD_COVERNOTE], log)) return false;
    bool lock_home = home_has_lock(w->home_order), lock_row = w->mod_on[MOD_LOCKROW];
    if (!sync_res_file(lock_home, "/usr/project/res/m3pfix_lock96.png", "m3pfix-lock96.png", "F26's home icon", log)) return false;
    if (!sync_res_file(lock_row, "/usr/project/res/m3pfix_lock52.png", "m3pfix-lock52.png", "F26's Settings icon", log)) return false;

    /* the wanted file: the factory table goes with the factory code; any other table needs the
     * 'always convert' patch */
    unsigned char *want = malloc(g_player_len);
    memcpy(want, g_player, g_player_len);
    cs_to_bytes(w->table, want + CS_TABLE_FILE_OFFSET);
    bool want_code = !table_is_factory(w->table);
    memcpy(want + CODE_FILE_OFFSET, want_code ? CODE_NEW : CODE_ORIG, CODE_BYTES);
    for (int m = 0; m < MOD_COUNT; m++) mod_write(want, m, w->mod_on[m]);
    home_write(want, w->home_order);
    {
        static char titles[LOCK_PLACES][LOCK_TITLE_BYTES];
        lock_titles(st, titles);
        lock_common_write(want, lock_home || lock_row, titles);
    }
    touch_write(want, w->touch);
    marquee_write(want, w->marquee);
    if (w->mod_on[MOD_BARMARKS])
        slider_write(want, (w->bar_off ? SL_NOBAR : w->barhl_off ? SL_NOHL : 0) | (w->slider_off ? SL_NOSLIDER : 0));
    else slider_write(want, 0);
    hold_write(want, w->mod_on[MOD_BARMARKS] ? w->hold : 0);
    dt_write(want, &w->dt);
    lockui_write(want, w->lockui);
    scroff_write(want, w->scroff);
    eq_write(want, &w->eq);

    Region r[MAX_REGIONS];
    int k = diff_regions(g_player, want, g_player_len, r);
    if (k == 0) {
        free(want);
        log("The device already has exactly this setting; nothing to do.");
        return true;
    }
    if (k < 0) {
        free(want);
        log("ERROR: too many separate changes at once.");
        return false;
    }
    size_t total = 0;
    for (int i = 0; i < k; i++) total += r[i].len;
    unsigned char *nb = malloc(total), *ob = malloc(total);
    for (int i = 0, pos = 0; i < k; pos += (int)r[i].len, i++) {
        memcpy(nb + pos, want + r[i].off, r[i].len);
        memcpy(ob + pos, g_player + r[i].off, r[i].len);
    }
    char md5_n[33], md5_o[33], md5_cur[33], md5_f[33];
    md5_hex(nb, total, md5_n);
    md5_hex(ob, total, md5_o);
    md5_hex(g_player, g_player_len, md5_cur);
    md5_hex(want, g_player_len, md5_f);

    static char script[16384];
    script[0] = 0;
    append(script, sizeof script, "%s", APPLY_HEAD);
    append_writes(script, sizeof script, "$N", r, k);
    append(script, sizeof script,
           "sync\n"
           "if [ \"$(md5sum $F | cut -d' ' -f1)\" = \"$4\" ]; then rm -f $N $O /tmp/m3pfix_apply.sh; echo OK; exit 0; fi\n"
           "echo 'ERR verify failed, restoring the previous bytes'\n");
    append_writes(script, sizeof script, "$O", r, k);
    append(script, sizeof script,
           "sync\n"
           "if [ \"$(md5sum $F | cut -d' ' -f1)\" = \"$3\" ]; then echo 'RESTORED: player is unchanged'; "
           "else echo 'ERR restore failed'; fi\n"
           "exit 1\n");

    bool pushed = dev_push(nb, total, "/tmp/m3pfix_new.bin", err, sizeof err) &&
                  dev_push(ob, total, "/tmp/m3pfix_old.bin", err, sizeof err) &&
                  dev_push((const unsigned char *)script, strlen(script), "/tmp/m3pfix_apply.sh", err, sizeof err);
    free(nb);
    free(ob);
    if (!pushed) {
        free(want);
        logf_(log, "ERROR: %s (nothing was written)", err);
        return false;
    }
    logf_(log, "Stopping the player and writing %d change(s), %zu bytes (the screen will freeze until the reboot)...",
          k, total);
    char run[512];
    snprintf(run, sizeof run, "sh /tmp/m3pfix_apply.sh %s %s %s %s", md5_n, md5_o, md5_cur, md5_f);
    if (!dev_shell(run, out, sizeof out, &rc, err, sizeof err)) {
        free(want);
        logf_(log, "ERROR: %s", err);
        log("The connection broke during the write. Do not unplug; reconnect, press 'Read player' and check the state.");
        return false;
    }
    if (rc != 0 || !strstr(out, "OK")) {
        free(want);
        logf_(log, "%s", out);
        if (strstr(out, "RESTORED"))
            log("The previous bytes were restored and verified: the player program is as before. Reboot the player.");
        else if (strstr(out, "restore failed"))
            log("WARNING: the player program could not be verified. Do not reboot yet: press 'Read player' to "
                "re-check, then write again. The official update (M3Pro.zip on the SD card, power-off upgrade) "
                "restores the whole system in any case.");
        else
            log("Nothing was written. If the player was stopped, reboot it.");
        return false;
    }
    memcpy(g_player, want, g_player_len);
    free(want);
    memcpy(st->device_table, w->table, sizeof(CsTable));
    st->table_factory = !want_code;
    st->code_patched = want_code;
    memcpy(st->mod_on, w->mod_on, sizeof st->mod_on);
    memset(st->mod_old, 0, sizeof st->mod_old); /* every switch now holds the current version */
    memcpy(st->home_order, w->home_order, sizeof st->home_order);
    memcpy(st->touch, w->touch, sizeof st->touch);
    st->marquee = w->marquee;
    st->marquee_old = false;
    st->dt = w->dt;
    st->lockui = w->lockui;
    st->barhl_off = w->barhl_off && w->mod_on[MOD_BARMARKS];
    st->bar_off = w->bar_off && w->mod_on[MOD_BARMARKS];
    st->slider_off = w->slider_off && w->mod_on[MOD_BARMARKS];
    st->slider_old = false;
    st->hold = w->mod_on[MOD_BARMARKS] ? w->hold : 0;
    memcpy(st->scroff, w->scroff, sizeof st->scroff);
    st->scroff_old = false;
    for (int p = 0; p < EQ_PRESETS; p++) {
        memcpy(st->eq.preset[p].freq, w->eq.preset[p].freq, sizeof st->eq.preset[p].freq);
        memcpy(st->eq.preset[p].gain, w->eq.preset[p].gain, sizeof st->eq.preset[p].gain);
    }
    log("Written and verified. Reboot the player to start it again.");
    return true;
}

bool pp_set_permanent_adb(PlayerState *st, bool on, LogFn log)
{
    char err[512], out[2048], cmd[1024];
    int rc;
    if (!st->connected) { log("ERROR: read the player first."); return false; }
    if (on) {
        char h[33];
        md5_hex(ADB_BOOT_SCRIPT, strlen(ADB_BOOT_SCRIPT), h);
        if (!dev_push((const unsigned char *)ADB_BOOT_SCRIPT, strlen(ADB_BOOT_SCRIPT), "/tmp/m3pfix_adb", err, sizeof err)) {
            logf_(log, "ERROR: %s (nothing was changed)", err);
            return false;
        }
        /* write under a hidden name (not matched by S??*), check it, then rename into place */
        snprintf(cmd, sizeof cmd,
                 "[ \"$(md5sum /tmp/m3pfix_adb | cut -d' ' -f1)\" = %s ] || { echo 'ERR upload damaged'; exit 1; }; "
                 "cp /tmp/m3pfix_adb /etc/init.d/.m3pfix_adb.new && chmod 755 /etc/init.d/.m3pfix_adb.new && sync && "
                 "[ \"$(md5sum /etc/init.d/.m3pfix_adb.new | cut -d' ' -f1)\" = %s ] && "
                 "mv /etc/init.d/.m3pfix_adb.new " ADB_SCRIPT " && sync && "
                 "[ \"$(md5sum " ADB_SCRIPT " | cut -d' ' -f1)\" = %s ] && echo DONE; "
                 "rm -f /tmp/m3pfix_adb /etc/init.d/.m3pfix_adb.new",
                 h, h, h);
    } else {
        snprintf(cmd, sizeof cmd, "rm -f " ADB_SCRIPT " && sync && [ ! -e " ADB_SCRIPT " ] && echo DONE");
    }
    if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    if (!strstr(out, "DONE")) {
        logf_(log, "ERROR: could not %s permanent ADB: %s", on ? "turn on" : "turn off", out);
        return false;
    }
    st->adb_permanent = on;
    st->adb_outdated = false;
    if (on) md5_hex(ADB_BOOT_SCRIPT, strlen(ADB_BOOT_SCRIPT), st->adb_md5);
    else st->adb_md5[0] = 0;
    logf_(log, on ? "Permanent ADB is ON: USB ADB starts automatically at every boot."
                  : "Permanent ADB is off: after the next reboot ADB needs the 10-tap trick again.");
    return true;
}

/* F11: the player shows the system clock as it is (no time zone is set on the device), so the clock
 * gets the PC's local time; hwclock -w copies it to the RTC (jz-rtc), so it survives a restart. */
void pp_read_clock(PlayerState *st)
{
    char out[64], err[256];
    int rc;
    st->clock_known = false;
    if (!dev_shell("date +%s", out, sizeof out, &rc, err, sizeof err) || rc != 0) return;
    char *end;
    long long t = strtoll(out, &end, 10);
    if (end == out) return;
    st->clock_epoch = t;
    st->clock_read_at = (long long)time(NULL);
    st->clock_known = true;
}

bool pp_set_clock(PlayerState *st, LogFn log)
{
    char cmd[256], out[256], err[512], ts[32];
    int rc;
    time_t now = time(NULL);
    strftime(ts, sizeof ts, "%Y-%m-%d %H:%M:%S", localtime(&now));
    snprintf(cmd, sizeof cmd, "date -s '%s' >/dev/null && hwclock -w && date '+%%Y-%%m-%%d %%H:%%M:%%S'", ts);
    if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    out[strcspn(out, "\r\n")] = 0;
    pp_read_clock(st);
    if (rc != 0) { logf_(log, "ERROR: could not set the clock: %s", out); return false; }
    logf_(log, "Clock set to the PC's local time: %s (also in the hardware clock). The status bar shows it "
               "from its next update.", out);
    return true;
}

bool pp_reboot(LogFn log)
{
    char err[512], out[256];
    int rc;
    /* reboot drops the connection, so the exit marker may never arrive: ignore the result */
    dev_shell("sync; reboot", out, sizeof out, &rc, err, sizeof err);
    log("Reboot requested. Without permanent ADB, re-enable ADB after the restart (10-tap trick).");
    return true;
}
