#ifndef M3PFIX_MODS_H
#define M3PFIX_MODS_H

#include <stdbool.h>

/* Fixed binary patches of /usr/project/bin/player (FW1.1.1), each on or off as a whole.
 * Designed and checked offline in research/investigations/<id>.md and research/work/<id>/patch.json. */
typedef struct {
    unsigned off;     /* file offset */
    unsigned len;
    const char *orig; /* factory bytes */
    const char *repl; /* patched bytes */
} ModEdit;

typedef struct {
    const char *id;    /* report id, e.g. "N2" */
    const char *title; /* short label for the window */
    const char *desc;  /* one or two sentences for the window */
    const ModEdit *edits;
    int count;
    bool optional;     /* not in the "Recommended" preset; shown as "(optional, not recommended)" */
    bool feature;      /* a new feature rather than a bug fix: not in the "Bug fixes only" preset */
} Mod;

enum { MOD_ADB_MS, MOD_LOCKSCREEN, MOD_UTF8, MOD_LISTPAD, MOD_LETTERBAR, MOD_BARMARKS, MOD_FOLDERLET, MOD_SDMOUNT, MOD_RESUME, MOD_SEEKWAIT, MOD_SKIPLIMIT, MOD_SCANWAIT, MOD_TOUCHWAKE, MOD_SCANCANCEL, MOD_EQGAIN, MOD_GAPLESS, MOD_CUEMULTI, MOD_CUEFOLDER, MOD_AUTOSAVE, MOD_CUETRACKNO, MOD_NODELETE, MOD_BOTTOMTAP, MOD_NOHOMESWIPE, MOD_LOGFLUSH, MOD_COVERNOTE, MOD_CLOCKKEEP, MOD_BITRATE, MOD_FOLDERPIC, MOD_REPLAYGAIN, MOD_COUNT };
extern const Mod MODS[MOD_COUNT];

/* Touch (B5): three separate tap-vs-move limits, in pixels of summed movement during one touch.
 * TOUCH_TAP: most views (text, list items, home icons, sliders, pager): a tap if the summed |dx| and
 *            the summed |dy| are each at most this (factory 1; `slti 2` at 0x6101fc and 0x610210).
 * TOUCH_BUTTON: settings rows and buttons: a tap if the summed |dx|+|dy| is at most this
 *            (factory 2; `slti 3` at 0x618f14).
 * TOUCH_LIST: scrolling lists start to scroll when the summed |dy| exceeds the summed |dx| by at
 *            least this (factory 1; 0x694b88..0x694b8f).
 * TOUCH_FLING (B5b): file browser rows and scrolling text (play-screen title, pictures, e-book) take a tap only
 *            if the finger's speed at release is at most this in |vx| and |vy| (factory 0 = exactly still;
 *            an 18-word block in item_touch_event 0x69f954 and scroll_text_touch_event 0x6980a4).
 * Writing the factory value writes the factory bytes. */
enum { TOUCH_TAP, TOUCH_BUTTON, TOUCH_LIST, TOUCH_FLING, TOUCH_COUNT };
typedef struct {
    const char *title; /* short label */
    const char *desc;  /* one sentence */
    int factory, min, max;
    const char *unit;  /* "px", or "" for a value without a unit */
} TouchParam;
extern const TouchParam TOUCH[TOUCH_COUNT];
void touch_factory(int v[TOUCH_COUNT]);
bool touch_is_factory(const int v[TOUCH_COUNT]);
bool touch_valid(const int v[TOUCH_COUNT]);
/* false if the bytes are neither factory nor a value m3pfix writes */
bool touch_read(const unsigned char *img, int v[TOUCH_COUNT]);
void touch_write(unsigned char *img, const int v[TOUCH_COUNT]);

/* Home screen order (F3): three parallel 9-entry switch jump tables (icon, click, title).
 * Entry 0 is the switch default and never changes; entries 1..8 are the grid slots, row by row.
 * order[s] = factory item id (1..8) shown in slot s+1, or 0 for an empty slot (a hidden item).
 * An empty slot uses the default case of the icon table (no picture; MiniGUI skips a zero-size bitmap)
 * and of the click table (does nothing), and a 5-word stub for the title, because the default title
 * case returns NULL: the stub returns "" and sits in the never-called test_enter_usb_disk_mode.
 * Empty slots may be anywhere (F12), and Settings can never be hidden (it leads to About and to ADB). */
#define HOME_SLOTS 8
#define HOME_SETTINGS_ID 5
extern const char *const HOME_ITEM_NAMES[HOME_SLOTS + 1]; /* index = item id; [0] = "(empty)" */
void home_factory(unsigned char order[HOME_SLOTS]);
bool home_is_factory(const unsigned char order[HOME_SLOTS]);
/* each id at most once, Settings present; empty slots (0) may be anywhere (F12) */
bool home_valid(const unsigned char order[HOME_SLOTS]);

/* 1 = patched, 0 = factory, -1 = anything else (a mix, or bytes of no known version). */
int mod_state(const unsigned char *img, int m);
void mod_write(unsigned char *img, int m, bool on);

/* Decode the home order from the image; false if the tables are not a consistent permutation. */
bool home_read(const unsigned char *img, unsigned char order[HOME_SLOTS]);
void home_write(unsigned char *img, const unsigned char order[HOME_SLOTS]);

/* Zero every byte that any m3pfix change may touch (the code page table and its code patch, every
 * mod, the touch limits, the home slots). The md5 of the result identifies FW1.1.1 whatever m3pfix wrote. */
void mask_patch_regions(unsigned char *img);

#endif
