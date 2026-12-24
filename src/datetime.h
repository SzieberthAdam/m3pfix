#ifndef M3PFIX_DATETIME_H
#define M3PFIX_DATETIME_H

#include <stdbool.h>

/* F25: date and time formats on the player's display (research/work/F25/patch.json, research/investigations/F25.md).
 * The patch formats the status bar clock and the lock screen's clock faces from strftime strings in a 296-byte
 * settings block that m3pfix builds from these choices. Off writes the factory bytes. */
enum { DT_DATES = 9 };
enum { DT_HOURS_PLAYER, DT_HOURS_24, DT_HOURS_12 };
typedef struct {
    bool on;
    int date;       /* DT_DATE_NAMES index, or -1: each clock face keeps its own date line */
    bool weekday;   /* the player's weekday name after the date */
    int hours;      /* DT_HOURS_*: the player's own 24-hour switch, or always 24 h / 12 h */
    bool ampm;      /* the AM/PM word in 12 h (on the lock screen's date line when the lock time has seconds) */
    bool lock_sec;  /* seconds on the lock screen */
    bool bar_sec;   /* seconds in the status bar (redrawn every second while the screen is on: more battery) */
    char lang[8];   /* the language of the AM/PM words (the player's language when set) */
    bool old;       /* read: on in its first form (face 0's time box still 161 px): the next write updates it */
} DtFormat;

extern const char *const DT_DATE_NAMES[DT_DATES]; /* "YYYY-MM-DD", ... */

void dt_off(DtFormat *d);
/* the usual format of a player language code (en, hu, de, zh_CN, ...) */
void dt_for_language(DtFormat *d, const char *code);
bool dt_equal(const DtFormat *a, const DtFormat *b);
/* a sample of the date ("" for each face's own; without the weekday) and of the time (for the window) */
void dt_sample_date(const DtFormat *d, char *out, int size);
void dt_sample_time(const DtFormat *d, bool bar, char *out, int size);

/* true if the bytes are factory (d->on = false) or F25 with a block m3pfix writes */
bool dt_read(const unsigned char *img, DtFormat *d);
void dt_write(unsigned char *img, const DtFormat *d);
void dt_mask(unsigned char *img);

#endif
