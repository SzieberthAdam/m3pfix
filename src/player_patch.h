#ifndef M3PFIX_PLAYER_PATCH_H
#define M3PFIX_PLAYER_PATCH_H

#include <stdbool.h>
#include "charsets.h"
#include "mods.h"

typedef void (*LogFn)(const char *line);

/* State of the connected player, filled by pp_connect(). */
typedef struct {
    bool connected;      /* device found, root shell works */
    bool firmware_ok;    /* player is FW1.1.1 (bytes outside the table match exactly) */
    bool table_factory;  /* table on the device equals the factory table */
    bool adb_permanent;  /* our boot script /etc/init.d/S89m3pfix_adb is installed */
    bool adb_outdated;   /* ... but not the one this m3pfix writes: off and on replaces it */
    char adb_md5[33];    /* MD5 of the installed boot script ("" if none or not read) */
    bool code_patched;   /* the "always convert" code patch is in place */
    bool font_custom;    /* F13: MiniGUI.cfg points at the custom font /data/m3pfix_font.ttf */
    bool font_trial;     /* ... and the player has not yet run a minute on it */
    bool language_known; /* language holds the menu language stored on the player (language.h) */
    int language;
    bool mod_on[MOD_COUNT];                 /* each fixed mod (mods.h) on the device */
    unsigned char home_order[HOME_SLOTS];   /* home screen order on the device */
    int touch[TOUCH_COUNT];                 /* touch limits on the device */
    CsTable device_table;
    char backup_path[512];
    bool clock_known;       /* the player's clock was read: */
    long long clock_epoch;  /* `date +%s` on the player (its wall clock is UTC: no time zone is set) */
    long long clock_read_at; /* this computer's time() when it was read */
} PlayerState;

/* What the player program should look like after pp_apply. */
typedef struct {
    CsTable table;
    bool mod_on[MOD_COUNT];
    unsigned char home_order[HOME_SLOTS];
    int touch[TOUCH_COUNT];
} PatchWanted;

/* The device state as a PatchWanted (to start editing from). */
void pp_wanted_from_state(const PlayerState *st, PatchWanted *w);

/* Install or remove the boot script that turns USB ADB on at every start (the same thing the
 * "tap the SD card row 10 times" trick does). The factory scripts are never edited. */
bool pp_set_permanent_adb(PlayerState *st, bool on, LogFn log);

/* Connect, identify the firmware, back up the player locally and read the current table. */
bool pp_connect(PlayerState *st, LogFn log);

/* Bring the player program to the wanted state: code page table (plus its companion code patch
 * whenever it is not the factory table), each fixed mod on or off, and the home order. Only the bytes
 * that differ are written; everything is verified, and rolled back if the result does not verify.
 * On success the player has been stopped; the caller should then offer a reboot. */
bool pp_apply(PlayerState *st, const PatchWanted *w, LogFn log);

/* Folder next to m3pfix.exe: m3pfix-data\<sub>, created if missing. */
void pp_data_dir(char *out, int size, const char *sub);

/* Reboot the device. */
bool pp_reboot(LogFn log);
/* F11: set the device clock and its RTC to the PC's local time. */
bool pp_set_clock(PlayerState *st, LogFn log);
/* Read the player's clock into st (clock_known, clock_epoch, clock_read_at). */
void pp_read_clock(PlayerState *st);

#endif
