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

/* A form of a mod that an earlier m3pfix release wrote. A player may hold it, so m3pfix recognises it as "on, an
 * older version" and replaces it with the current bytes on the next write. Every byte a released version wrote is
 * listed, with the factory bytes, also where the current version writes the same; ranges may differ from the
 * current ones. The first release was m3pfix 1.0 (2026-12-15); forms that never left the owner's player are not
 * listed. */
typedef struct {
    const char *release; /* the first m3pfix release that wrote it, e.g. "1.0" */
    const ModEdit *edits;
    int count;
} ModOld;

typedef struct {
    const char *id;    /* report id, e.g. "N2" */
    const char *title; /* short label for the window */
    const char *desc;  /* one or two sentences for the window */
    const ModEdit *edits;
    int count;
    bool optional;     /* not in the "Recommended" preset; shown as "(optional, not recommended)" */
    bool feature;      /* a new feature rather than a bug fix: not in the "Bug fixes only" preset */
    const ModOld *old; /* released older forms, newest first (NULL: none) */
    int old_count;
} Mod;

enum { MOD_ADB_MS, MOD_LOCKSCREEN, MOD_UTF8, MOD_LISTPAD, MOD_LETTERBAR, MOD_BARMARKS, MOD_FOLDERLET, MOD_SDMOUNT, MOD_RESUME, MOD_SEEKWAIT, MOD_SKIPLIMIT, MOD_SCANWAIT, MOD_TOUCHWAKE, MOD_SCANCANCEL, MOD_EQGAIN, MOD_GAPLESS, MOD_CUEMULTI, MOD_CUEFOLDER, MOD_AUTOSAVE, MOD_CUETRACKNO, MOD_NODELETE, MOD_BOTTOMTAP, MOD_NOHOMESWIPE, MOD_LOGFLUSH, MOD_COVERNOTE, MOD_CLOCKKEEP, MOD_BITRATE, MOD_FOLDERPIC, MOD_REPLAYGAIN, MOD_SHUFFLEGAP, MOD_SEEKPOS, MOD_SEEKCLICK, MOD_COVERFAST, MOD_LOCKROW, MOD_RESUMEPAUSE, MOD_WAKENP, MOD_COUNT };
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
#define HOME_ITEMS 9      /* item ids 1..9; 9 = F26's instant lock screen (code in print_db_list) */
#define HOME_LOCK_ID 9
extern const char *const HOME_ITEM_NAMES[HOME_ITEMS + 1]; /* index = item id; [0] = "(empty)" */
bool home_has_lock(const unsigned char order[HOME_SLOTS]);

/* F26: the shared part of the instant lock screen (its title per player language place), written when home item 9
 * is placed or MOD_LOCKROW is on, the factory bytes otherwise. */
#define LOCK_PLACES 11
#define LOCK_TITLE_BYTES 48
void lock_common_write(unsigned char *img, bool on, const char titles[LOCK_PLACES][LOCK_TITLE_BYTES]);
bool lock_common_present(const unsigned char *img);
void home_factory(unsigned char order[HOME_SLOTS]);
bool home_is_factory(const unsigned char order[HOME_SLOTS]);
/* each id at most once, Settings present; empty slots (0) may be anywhere (F12) */
bool home_valid(const unsigned char order[HOME_SLOTS]);

/* Scrolling texts (F24): a text that does not fit its box shows its start for 3 s, scrolls to its end, waits, scrolls
 * back, and so on. One code in the player for all parts; a mask word says which parts move. Mask 0 = factory bytes. */
enum { MARQUEE_NOWPLAYING = 1, MARQUEE_SONGINFO = 2, MARQUEE_FILES = 4, MARQUEE_OTHER = 8, MARQUEE_ALL = 15 };
enum { MARQUEE_PARTS = 4 };
typedef struct {
    const char *title; /* short label */
    const char *desc;  /* one sentence */
    int bit;
} MarqueePart;
extern const MarqueePart MARQUEE[MARQUEE_PARTS];
/* the mask on the player, 0 for the factory bytes, -1 for anything else; with MARQUEE_OLD added when the Now Playing
 * part is on without its layout words (the first form): the next write adds them */
enum { MARQUEE_OLD = 0x100 };
int marquee_read(const unsigned char *img);
void marquee_write(unsigned char *img, int mask);

/* F27: the lock screen without the playing song, or with it but without its buttons (0 = factory bytes) */
enum { LOCKUI_NO_SONG = 1, LOCKUI_NO_BUTTONS = 2 };
int lockui_read(const unsigned char *img); /* -1: bytes of no known form */
void lockui_write(unsigned char *img, int m);

/* F30: the screen-off time in seconds on battery ([0]) and on the charger ([1]); 0 = the player's own setting (Backlight
 * time), SCROFF_NEVER = never; both 0 = the factory bytes */
enum { SCROFF_NEVER = 32767, SCROFF_CHOICE_COUNT = 16 };
extern const int SCROFF_CHOICES[SCROFF_CHOICE_COUNT];
int scroff_read(const unsigned char *img, int v[2]); /* 1 on, 2 on in the first form (older), 0 factory, -1 bytes of no known form */
void scroff_write(unsigned char *img, const int v[2]);

/* The Slider block (F9's switches, and F24's file rows with the letter bar off): SL_NOHL no highlight of the letters
 * on screen, SL_NOBAR no letter bar (no strip, the right edge scrolls the list, file names reach x 328), SL_NOSLIDER
 * no position slider.  Only with F9's bytes there; without them it reads 0. */
enum { SL_NOHL = 1, SL_NOBAR = 2, SL_NOSLIDER = 4, SL_OLD = 8 };
int slider_read(const unsigned char *img);       /* the mask (SL_OLD: F9 without the slider redraw), -1 for words of no known form */
void slider_write(unsigned char *img, int mask); /* after mod_write and marquee_write */
void slider_normalize(unsigned char *img);       /* the words as F9 and F24 write them, for mod_state and marquee_read */
/* The slider hold: the letter bar and the slider stay this many 100 ms ticks after the list stops (0 = the player's own:
 * gone at the end of a fling and at a new touch; HOLD_ALWAYS: always there).  Only with F9; 0 = the factory bytes. */
enum { HOLD_CHOICE_COUNT = 8, HOLD_DEFAULT = 15, HOLD_ALWAYS = 255 };  /* HOLD_ALWAYS: never gone, drawn on every draw (not -1: that is "unknown") */
extern const int HOLD_CHOICES[HOLD_CHOICE_COUNT];
int hold_read(const unsigned char *img, bool *old); /* the ticks, 0 factory, -1 bytes of no known form; old: its first form */
void hold_write(unsigned char *img, int ticks);

/* 1 = the current version, 0 = factory, 2 = a released older version (Mod.old), -1 = anything else (a mix, or
 * bytes of no known version). */
int mod_state(const unsigned char *img, int m);
/* Writes the current version (on) or the factory bytes (off); an older version found in img is first undone. */
void mod_write(unsigned char *img, int m, bool on);

/* Decode the home order from the image; false if the tables are not a consistent permutation. */
bool home_read(const unsigned char *img, unsigned char order[HOME_SLOTS]);
void home_write(unsigned char *img, const unsigned char order[HOME_SLOTS]);

/* Zero every byte that any m3pfix change may touch (the code page table and its code patch, every
 * mod, the touch limits, the home slots). The md5 of the result identifies FW1.1.1 whatever m3pfix wrote. */
void mask_patch_regions(unsigned char *img);

#endif
