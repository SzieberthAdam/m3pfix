#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "device.h"
#include "i18n.h"
#include "language.h"
#include "md5.h"
#include "resources.h"

#define DB "/data/userfs/song.db"
#define TMP_PAGE "/tmp/m3pfix_db_page"

const Language LANGUAGES[LANG_COUNT] = {
    {0, "zh_CN", N_("Chinese (Simplified)")}, {1, "zh_TW", N_("Chinese (Traditional)")}, {2, "en", N_("English")},
    {5, "ja", N_("Japanese")}, {6, "ko", N_("Korean")}, {3, "fr", N_("French")}, {4, "de", N_("German")},
    {8, "es", N_("Spanish")}, {9, "th", N_("Thai")}, {7, "ru", N_("Russian")}, {10, "it", N_("Italian")},
};

const Language *lang_by_value(int value)
{
    for (int i = 0; i < LANG_COUNT; i++)
        if (LANGUAGES[i].value == value) return &LANGUAGES[i];
    return NULL;
}

static void logf_(LogFn log, const char *fmt, ...)
{
    char line[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    log(line);
}

/* ---- the few SQLite file-format pieces needed (https://www.sqlite.org/fileformat2.html) ---- */

static unsigned be16(const unsigned char *p) { return (unsigned)p[0] << 8 | p[1]; }
static unsigned long be32(const unsigned char *p)
{
    return (unsigned long)p[0] << 24 | (unsigned long)p[1] << 16 | (unsigned long)p[2] << 8 | p[3];
}

/* SQLite varint; returns its length (0 if it runs past end) */
static int varint(const unsigned char *p, const unsigned char *end, unsigned long long *v)
{
    *v = 0;
    for (int i = 0; i < 9; i++) {
        if (p + i >= end) return 0;
        if (i == 8) { *v = (*v << 8) | p[i]; return 9; }
        *v = (*v << 7) | (p[i] & 0x7f);
        if (!(p[i] & 0x80)) return i + 1;
    }
    return 0;
}

static unsigned long long serial_size(unsigned long long t)
{
    static const unsigned char n[] = {0, 1, 2, 3, 4, 6, 8, 8, 0, 0};
    if (t < 10) return n[t];
    return t >= 12 ? (t - 12) / 2 : 0;
}

static bool serial_int(unsigned long long t, const unsigned char *p, long long *v)
{
    if (t == 8) { *v = 0; return true; }
    if (t == 9) { *v = 1; return true; }
    if (t < 1 || t > 6) return false;
    int n = (int)serial_size(t);
    long long x = (signed char)p[0];
    for (int i = 1; i < n; i++) x = x * 256 + p[i];
    *v = x;
    return true;
}

typedef struct {
    unsigned page_size, usable;
} DbInfo;

static bool db_info(const unsigned char *p1, size_t len, DbInfo *d, char *err, int err_size)
{
    if (len < 512 || memcmp(p1, "SQLite format 3", 16) != 0) { snprintf(err, err_size, "song.db is not an SQLite 3 database"); return false; }
    unsigned ps = be16(p1 + 16);
    d->page_size = ps == 1 ? 65536 : ps;
    d->usable = d->page_size - p1[20];
    return true;
}

/* Pages of song.db, from the device or from an image in memory. A returned page stays valid until the next call. */
typedef const unsigned char *(*GetPage)(void *ctx, unsigned long n, char *err, int err_size);

/* Look for the table in one leaf page of sqlite_master (hoff: 100 on page 1, else 0). */
static bool scan_leaf(const unsigned char *pg, unsigned hoff, const DbInfo *d, const char *table, unsigned long *root)
{
    const unsigned char *h = pg + hoff, *end = pg + d->usable;
    unsigned cells = be16(h + 3);
    unsigned long X = d->usable - 35, M = (d->usable - 12) * 32 / 255 - 23;
    for (unsigned c = 0; c < cells; c++) {
        unsigned off = be16(h + 8 + 2 * c);
        if (off >= d->usable) break;
        const unsigned char *q = pg + off;
        unsigned long long payload, rowid, hdr;
        int k = varint(q, end, &payload);
        if (!k) break;
        q += k;
        if (!(k = varint(q, end, &rowid))) break;
        q += k;
        unsigned long local = payload <= X ? (unsigned long)payload : M + (unsigned long)((payload - M) % (d->usable - 4));
        if (payload > X && local > X) local = M;
        const unsigned char *rec = q, *rec_end = q + local;
        if (rec_end > end) break;
        if (!(k = varint(rec, rec_end, &hdr))) break;
        const unsigned char *t = rec + k, *body = rec + hdr;
        unsigned long long types[5];
        int nt = 0;
        while (t < rec + hdr && nt < 5) {
            if (!(k = varint(t, rec + hdr, &types[nt]))) break;
            t += k;
            nt++;
        }
        if (nt < 4) continue;
        /* columns: type, name, tbl_name, rootpage, sql */
        const unsigned char *col = body;
        unsigned long long name_len = serial_size(types[1]);
        col += serial_size(types[0]);
        bool is_table = types[0] >= 13 && serial_size(types[0]) == 5 && memcmp(body, "table", 5) == 0;
        const unsigned char *name = col;
        col += name_len + serial_size(types[2]);
        if (col + serial_size(types[3]) > rec_end) continue;
        long long rp;
        if (is_table && types[1] >= 13 && name_len == strlen(table) && memcmp(name, table, name_len) == 0 &&
            serial_int(types[3], col, &rp) && rp > 1) {
            *root = (unsigned long)rp;
            return true;
        }
    }
    return false;
}

/* Find a table's root page in sqlite_master: page 1, and when the schema has grown past it, the b-tree under it. */
static bool root_page(GetPage get, void *ctx, const DbInfo *d, const char *table, unsigned long *root,
                      char *err, int err_size)
{
    /* the pages still to look at; an interior page adds its children */
    unsigned long todo[256];
    int n = 0, seen = 0;
    todo[n++] = 1;
    while (n > 0) {
        unsigned long pno = todo[--n];
        if (++seen > 1000) { snprintf(err, err_size, "song.db: damaged schema"); return false; }
        const unsigned char *pg = get(ctx, pno, err, err_size);
        if (!pg) return false;
        unsigned hoff = pno == 1 ? 100 : 0;
        const unsigned char *h = pg + hoff;
        if (h[0] == 0x0d) {
            if (scan_leaf(pg, hoff, d, table, root)) return true;
        } else if (h[0] == 0x05) {
            unsigned cells = be16(h + 3);
            if (n + (int)cells + 1 > (int)(sizeof todo / sizeof todo[0])) { snprintf(err, err_size, "song.db: schema too large"); return false; }
            todo[n++] = be32(h + 8);                    /* the right-most child */
            for (unsigned c = cells; c-- > 0;) {
                unsigned off = be16(h + 12 + 2 * c);
                if (off + 4 > d->usable) { snprintf(err, err_size, "song.db: damaged schema"); return false; }
                todo[n++] = be32(pg + off);             /* the left child of each cell */
            }
        } else {
            snprintf(err, err_size, "song.db: damaged schema page %lu", pno);
            return false;
        }
    }
    snprintf(err, err_size, "song.db has no %s table", table);
    return false;
}

/* The single row of the LANGUAGE table: its rowid and value. */
static bool read_row(const unsigned char *pg, const DbInfo *d, unsigned long long *rowid, int *value,
                     char *err, int err_size)
{
    const unsigned char *end = pg + d->usable;
    if (pg[0] != 0x0d || be16(pg + 3) != 1) { snprintf(err, err_size, "song.db: the LANGUAGE table is not one row"); return false; }
    unsigned off = be16(pg + 8);
    if (off >= d->usable) { snprintf(err, err_size, "song.db: damaged LANGUAGE page"); return false; }
    const unsigned char *q = pg + off;
    unsigned long long payload, hdr, type;
    int k = varint(q, end, &payload);
    if (!k) goto bad;
    q += k;
    if (!(k = varint(q, end, rowid))) goto bad;
    q += k;
    if (q + payload > end || !(k = varint(q, end, &hdr)) || !varint(q + k, q + hdr, &type)) goto bad;
    long long v;
    if (!serial_int(type, q + hdr, &v) || v < 0 || v > 255) goto bad;
    *value = (int)v;
    return true;
bad:
    snprintf(err, err_size, "song.db: unexpected LANGUAGE record");
    return false;
}

/* pull one page of song.db through /tmp */
static unsigned char *pull_page(unsigned page_size, unsigned long page, char *err, int err_size)
{
    char cmd[256], out[256];
    int rc;
    snprintf(cmd, sizeof cmd, "dd if=" DB " of=" TMP_PAGE " bs=%u skip=%lu count=1 2>/dev/null", page_size, page - 1);
    if (!dev_shell(cmd, out, sizeof out, &rc, err, err_size)) return NULL;
    unsigned char *b = NULL;
    size_t len = 0;
    bool ok = dev_pull(TMP_PAGE, &b, &len, err, err_size);
    dev_shell("rm -f " TMP_PAGE, out, sizeof out, &rc, err, err_size);
    if (!ok) return NULL;
    if (len != page_size) { free(b); snprintf(err, err_size, "short read of song.db page %lu", page); return NULL; }
    return b;
}

typedef struct {
    unsigned page_size;
    unsigned char *p1, *cur;
} DevPages;

static const unsigned char *dev_get(void *ctx, unsigned long n, char *err, int err_size)
{
    DevPages *dp = ctx;
    if (n == 1) return dp->p1;
    free(dp->cur);
    dp->cur = pull_page(dp->page_size, n, err, err_size);
    return dp->cur;
}

typedef struct {
    DbInfo d;
    unsigned char *p1, *pg;
    unsigned long root;
    unsigned long long rowid;
    int value;
} LangPages;

static bool load_pages(LangPages *lp, char *err, int err_size)
{
    memset(lp, 0, sizeof *lp);
    lp->p1 = pull_page(4096, 1, err, err_size);
    if (!lp->p1 || !db_info(lp->p1, 4096, &lp->d, err, err_size)) return false;
    if (lp->d.page_size != 4096) {
        free(lp->p1);
        if (!(lp->p1 = pull_page(lp->d.page_size, 1, err, err_size))) return false;
    }
    DevPages dp = {lp->d.page_size, lp->p1, NULL};
    bool found = root_page(dev_get, &dp, &lp->d, "LANGUAGE", &lp->root, err, err_size);
    free(dp.cur);
    if (!found) return false;
    if (!(lp->pg = pull_page(lp->d.page_size, lp->root, err, err_size))) return false;
    return read_row(lp->pg, &lp->d, &lp->rowid, &lp->value, err, err_size);
}

static void free_pages(LangPages *lp)
{
    free(lp->p1);
    free(lp->pg);
}

bool lang_read(int *value, char *err, int err_size)
{
    LangPages lp;
    bool ok = load_pages(&lp, err, err_size);
    if (ok) *value = lp.value;
    free_pages(&lp);
    return ok;
}

/* Rewrite the LANGUAGE leaf page (lp->pg) with its one row (payload 3, the old rowid, header [2, type 1], value)
 * and bump the file change counter in page 1 (lp->p1). Checks the result by reading it back. */
static bool rebuild(LangPages *lp, int value, char *err, int err_size)
{
    unsigned U = lp->d.usable;
    unsigned char cell[16], rid[9];
    int rn = 0;
    unsigned long long r = lp->rowid;
    do { rid[rn++] = (unsigned char)(r & 0x7f); r >>= 7; } while (r && rn < 8);
    if (r) { snprintf(err, err_size, "song.db: LANGUAGE rowid too large"); return false; }
    int n = 0;
    cell[n++] = 3;
    for (int i = rn - 1; i >= 0; i--) cell[n++] = rid[i] | (i ? 0x80 : 0);
    cell[n++] = 2;
    cell[n++] = 1;
    cell[n++] = (unsigned char)value;
    unsigned char *pg = lp->pg;
    memset(pg, 0, U); /* the reserved bytes at the end of the page stay */
    unsigned start = U - (unsigned)n;
    pg[0] = 0x0d;
    pg[4] = 1;
    pg[5] = pg[8] = (unsigned char)(start >> 8);
    pg[6] = pg[9] = (unsigned char)start;
    memcpy(pg + start, cell, n);
    unsigned long long rowid2;
    int v2;
    if (!read_row(pg, &lp->d, &rowid2, &v2, err, err_size) || v2 != value || rowid2 != lp->rowid) {
        if (!err[0]) snprintf(err, err_size, "internal check of the new page failed");
        return false;
    }
    /* file change counter +1, and the matching "version valid for" number */
    unsigned long cnt = be32(lp->p1 + 24) + 1;
    for (int i = 0; i < 4; i++) lp->p1[24 + i] = lp->p1[92 + i] = (unsigned char)(cnt >> (24 - 8 * i));
    return true;
}

typedef struct {
    const unsigned char *db;
    size_t len;
    unsigned page_size;
} MemPages;

static const unsigned char *mem_get(void *ctx, unsigned long n, char *err, int err_size)
{
    MemPages *m = ctx;
    if (n < 1 || (size_t)n * m->page_size > m->len) { snprintf(err, err_size, "song.db is too short"); return NULL; }
    return m->db + (size_t)(n - 1) * m->page_size;
}

bool lang_patch_image(unsigned char *db, size_t len, int value, char *err, int err_size)
{
    LangPages lp;
    memset(&lp, 0, sizeof lp);
    err[0] = 0;
    if (!db_info(db, len, &lp.d, err, err_size)) return false;
    unsigned ps = lp.d.page_size;
    MemPages mp = {db, len, ps};
    if (len < ps || !root_page(mem_get, &mp, &lp.d, "LANGUAGE", &lp.root, err, err_size)) return false;
    if ((size_t)lp.root * ps > len) { snprintf(err, err_size, "song.db is too short"); return false; }
    lp.p1 = db;
    lp.pg = db + (size_t)(lp.root - 1) * ps;
    return read_row(lp.pg, &lp.d, &lp.rowid, &lp.value, err, err_size) && rebuild(&lp, value, err, err_size);
}

/* The same stop as the program writer (player_patch.c): SIGTERM, then SIGKILL after a sync. Stopped this way the
 * player saves nothing, so it cannot write its old language back. */
static const char *STOP =
    "killall player_daemon 2>/dev/null; killall player 2>/dev/null; i=0; "
    "while pidof player >/dev/null && [ $i -lt 5 ]; do sleep 1; i=$((i+1)); done; "
    "if pidof player >/dev/null; then sync; killall -9 player 2>/dev/null; fi; i=0; "
    "while pidof player >/dev/null && [ $i -lt 10 ]; do sleep 1; i=$((i+1)); done; "
    "pidof player >/dev/null && echo RUNNING || echo STOPPED";

static bool put_page(const unsigned char *page, unsigned page_size, unsigned long n, char *err, int err_size)
{
    char cmd[512], out[256], h[33];
    int rc;
    md5_hex(page, page_size, h);
    if (!dev_push(page, page_size, TMP_PAGE, err, err_size)) return false;
    snprintf(cmd, sizeof cmd,
             "[ \"$(md5sum " TMP_PAGE " | cut -d' ' -f1)\" = %s ] && "
             "dd if=" TMP_PAGE " of=" DB " bs=%u seek=%lu count=1 conv=notrunc 2>/dev/null && sync && "
             "[ \"$(dd if=" DB " bs=%u skip=%lu count=1 2>/dev/null | md5sum | cut -d' ' -f1)\" = %s ] && echo DONE; "
             "rm -f " TMP_PAGE,
             h, page_size, n - 1, page_size, n - 1, h);
    if (!dev_shell(cmd, out, sizeof out, &rc, err, err_size)) return false;
    if (!strstr(out, "DONE")) { snprintf(err, err_size, "page %lu of song.db did not verify: %.100s", n, out); return false; }
    return true;
}

/* Store the language value in song.db, with the player stopped (read after the stop, so the pages cannot change
 * under us), and check it; name is for the log. */
static bool write_value_stopped(int value, const char *name, LogFn log)
{
    char err[512];
    LangPages lp;
    bool ok = load_pages(&lp, err, sizeof err);
    if (ok && lp.value == value) {
        logf_(log, "The player is already set to %s.", name);
    } else if (ok) {
        err[0] = 0;
        ok = rebuild(&lp, value, err, sizeof err) &&
             put_page(lp.pg, lp.d.page_size, lp.root, err, sizeof err) &&
             put_page(lp.p1, lp.d.page_size, 1, err, sizeof err);
        if (ok) {
            int check_value = -1;
            ok = lang_read(&check_value, err, sizeof err) && check_value == value;
            if (ok) logf_(log, "Language set to %s; the player restarts in it.", name);
        }
        if (!ok) logf_(log, "ERROR: the language could not be written: %s", err);
    } else {
        logf_(log, "ERROR: %s; the language was not written.", err);
    }
    free_pages(&lp);
    return ok;
}

bool lang_set(int value, LogFn log)
{
    char err[512], out[256];
    int rc;
    const Language *l = lang_by_value(value);
    if (!l) { log("ERROR: unknown language."); return false; }
    if (!dev_init(err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    char check[300];
    snprintf(check, sizeof check,
             "[ -f " DB " ] && [ ! -e " DB "-journal ] && [ ! -e " DB "-wal ] && [ -d /usr/project/res/language/%s ] && echo OK",
             l->code);
    if (!dev_shell(check, out, sizeof out, &rc, err, sizeof err) || !strstr(out, "OK")) {
        log("ERROR: the player's database is busy or missing; the language was not changed. Restart the player and try again.");
        return false;
    }
    log("Stopping the player...");
    if (!dev_shell(STOP, out, sizeof out, &rc, err, sizeof err) || !strstr(out, "STOPPED")) {
        logf_(log, "ERROR: the player did not stop (%s); nothing was written.", err[0] ? err : out);
        return false;
    }
    bool ok = write_value_stopped(value, l->name, log);
    /* the player was stopped: always start it again */
    pp_reboot(log);
    return ok;
}

/* ---- language slots (F23): English, Chinese, Japanese and Korean fixed; the six others take any of seven ---- */

static const char *const FOLDER[SLOT_COUNT] = {"zh_CN", "zh_TW", "en", "fr", "de", "ja", "ko", "ru", "es", "th", "it"};

const SlotLanguage SLOT_LANGUAGES[SLOT_LANGUAGE_COUNT] = {
    {"zh_CN", "\xe7\xae\x80\xe4\xbd\x93\xe4\xb8\xad\xe6\x96\x87", N_("Chinese (Simplified)")},
    {"zh_TW", "\xe7\xb9\x81\xe9\xab\x94\xe4\xb8\xad\xe6\x96\x87", N_("Chinese (Traditional)")},
    {"en", "English", N_("English")},
    {"ja", "\xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e", N_("Japanese")},
    {"ko", "\xed\x95\x9c\xea\xb5\xad\xec\x96\xb4", N_("Korean")},
    {"fr", "fran\xc3\xa7" "ais", N_("French")},
    {"de", "Deutsch", N_("German")},
    {"es", "espa\xc3\xb1ol", N_("Spanish")},
    {"th", "\xe0\xb8\xa0\xe0\xb8\xb2\xe0\xb8\xa9\xe0\xb8\xb2\xe0\xb9\x84\xe0\xb8\x97\xe0\xb8\xa2", N_("Thai")},
    {"ru", "\xd0\xa0\xd1\x83\xd1\x81\xd1\x81\xd0\xba\xd0\xb8\xd0\xb9", N_("Russian")},
    {"it", "Italiano", N_("Italian")},
    /* the languages m3pfix brings (resources/m3pfix-player-<code>.txt), by English name */
    {"sq", "Shqip", N_("Albanian"), true},
    {"be", "\xd0\x91\xd0\xb5\xd0\xbb\xd0\xb0\xd1\x80\xd1\x83\xd1\x81\xd0\xba\xd0\xb0\xd1\x8f", N_("Belarusian"), true},
    {"bg", "\xd0\x91\xd1\x8a\xd0\xbb\xd0\xb3\xd0\xb0\xd1\x80\xd1\x81\xd0\xba\xd0\xb8", N_("Bulgarian"), true},
    {"ca", "Catal\xc3\xa0", N_("Catalan"), true},
    {"hr", "Hrvatski", N_("Croatian"), true},
    {"cs", "\xc4\x8c" "e\xc5\xa1tina", N_("Czech"), true},
    {"da", "Dansk", N_("Danish"), true},
    {"nl", "Nederlands", N_("Dutch"), true},
    {"et", "Eesti", N_("Estonian"), true},
    {"fi", "Suomi", N_("Finnish"), true},
    {"gl", "Galego", N_("Galician"), true},
    {"el", "\xce\x95\xce\xbb\xce\xbb\xce\xb7\xce\xbd\xce\xb9\xce\xba\xce\xac", N_("Greek"), true},
    {"hu", "Magyar", N_("Hungarian"), true},
    {"is", "\xc3\x8dslenska", N_("Icelandic"), true},
    {"id", "Bahasa Indonesia", N_("Indonesian"), true},
    {"lv", "Latvie\xc5\xa1u", N_("Latvian"), true},
    {"lt", "Lietuvi\xc5\xb3", N_("Lithuanian"), true},
    {"mk", "\xd0\x9c\xd0\xb0\xd0\xba\xd0\xb5\xd0\xb4\xd0\xbe\xd0\xbd\xd1\x81\xd0\xba\xd0\xb8", N_("Macedonian"), true},
    {"nb", "Norsk", N_("Norwegian"), true},
    {"pl", "Polski", N_("Polish"), true},
    {"pt", "Portugu\xc3\xaas", N_("Portuguese"), true},
    {"ro", "Rom\xc3\xa2n\xc4\x83", N_("Romanian"), true},
    {"sr", "Srpski", N_("Serbian"), true},
    {"sk", "Sloven\xc4\x8dina", N_("Slovak"), true},
    {"sl", "Sloven\xc5\xa1\xc4\x8dina", N_("Slovenian"), true},
    {"sv", "Svenska", N_("Swedish"), true},
    {"tr", "T\xc3\xbcrk\xc3\xa7" "e", N_("Turkish"), true},
    {"uk", "\xd0\xa3\xd0\xba\xd1\x80\xd0\xb0\xd1\x97\xd0\xbd\xd1\x81\xd1\x8c\xd0\xba\xd0\xb0", N_("Ukrainian"), true},
};

#define RES "/usr/project/res"
#define LANG_DIR RES "/language"
#define SLOT_DIR RES "/m3pfix_lang"

bool slots_equal(const LangSlots a, const LangSlots b)
{
    for (int i = 0; i < SLOT_COUNT; i++)
        if (strcmp(a[i], b[i])) return false;
    return true;
}

void slots_factory(LangSlots s)
{
    memset(s, 0, sizeof(LangSlots));
    for (int i = 0; i < SLOT_COUNT; i++) snprintf(s[i], sizeof s[i], "%s", FOLDER[i]);
}

bool slots_is_factory(const LangSlots s)
{
    for (int i = 0; i < SLOT_COUNT; i++)
        if (strcmp(s[i], FOLDER[i])) return false;
    return true;
}

const SlotLanguage *slot_language(const char *code)
{
    for (int i = 0; i < SLOT_LANGUAGE_COUNT; i++)
        if (!strcmp(SLOT_LANGUAGES[i].code, code)) return &SLOT_LANGUAGES[i];
    return NULL;
}

static bool chinese(const char *c);
static bool ja_ko(const char *c);

bool slot_fixed(int slot) { return slot == 0 || slot == 1 || slot == SLOT_ENGLISH || slot == 5 || slot == 6; }

bool slot_language_fixed(const char *code) { return chinese(code) || ja_ko(code) || !strcmp(code, "en"); }

static bool chinese(const char *c) { return !strcmp(c, "zh_CN") || !strcmp(c, "zh_TW"); }
static bool ja_ko(const char *c) { return !strcmp(c, "ja") || !strcmp(c, "ko"); }

bool slot_allows(int slot, const char *code)
{
    if (slot < 0 || slot >= SLOT_COUNT || !slot_language(code)) return false;
    if (slot_fixed(slot)) return !strcmp(code, FOLDER[slot]);
    return !chinese(code) && !ja_ko(code) && strcmp(code, "en");
}

bool slots_valid(const LangSlots s, char *why, int why_size)
{
    for (int i = 0; i < SLOT_COUNT; i++) {
        if (!slot_allows(i, s[i])) { snprintf(why, why_size, "slot %d (%s) cannot hold '%s'", i, FOLDER[i], s[i]); return false; }
        for (int j = 0; j < i; j++)
            if (!strcmp(s[i], s[j])) { snprintf(why, why_size, "'%s' is in two slots", s[i]); return false; }
    }
    return true;
}

bool slots_read(LangSlots s, char *err, int err_size)
{
    char out[512];
    int rc;
    slots_factory(s);
    if (!dev_shell("cat " SLOT_DIR "/slots 2>/dev/null; echo END", out, sizeof out, &rc, err, err_size)) return false;
    if (!strncmp(out, "END", 3)) return true; /* never changed: factory */
    LangSlots r;
    memset(r, 0, sizeof r);
    int n = 0;
    for (char *t = strtok(out, " \r\n"); t && strcmp(t, "END") && n < SLOT_COUNT; t = strtok(NULL, " \r\n"))
        snprintf(r[n++], sizeof r[0], "%s", t);
    char why[200];
    if (n != SLOT_COUNT || !slots_valid(r, why, sizeof why)) {
        snprintf(err, err_size, "the player's language list (" SLOT_DIR "/slots) is damaged");
        return false;
    }
    memcpy(s, r, sizeof r);
    return true;
}

bool eq_names_read(EqSet *e, char *err, int err_size)
{
    char out[1024];
    int rc;
    for (int p = 0; p < EQ_PRESETS; p++) {
        snprintf(e->preset[p].key, sizeof e->preset[p].key, "%s", EQ_KEYS[p]);
        e->preset[p].name[0] = 0;
    }
    if (!dev_shell("cat " SLOT_DIR "/eq 2>/dev/null; echo END", out, sizeof out, &rc, err, err_size)) return false;
    if (!strncmp(out, "END", 3)) return true; /* never changed: factory */
    EqSet n = *e;
    int p = 0;
    for (char *line = strtok(out, "\r\n"); line && strcmp(line, "END") && p < EQ_PRESETS; line = strtok(NULL, "\r\n"), p++) {
        char *bar = strchr(line, '|');
        if (!bar) break;
        *bar = 0;
        snprintf(n.preset[p].key, sizeof n.preset[p].key, "%s", line);
        snprintf(n.preset[p].name, sizeof n.preset[p].name, "%s", bar + 1);
    }
    char why[200];
    for (int k = 0; k < EQ_PRESETS; k++) /* curves and customs are not part of this check */
        for (int b = 0; b < EQ_BANDS; b++) { n.preset[k].freq[b] = 1000; n.preset[k].gain[b] = 0; }
    memset(n.custom, 0, sizeof n.custom);
    if (p != EQ_PRESETS || !eq_valid(&n, why, sizeof why)) {
        snprintf(err, err_size, "the player's EQ names (" SLOT_DIR "/eq) are damaged");
        return false;
    }
    for (int k = 0; k < EQ_PRESETS; k++) {
        memcpy(e->preset[k].key, n.preset[k].key, sizeof n.preset[k].key);
        memcpy(e->preset[k].name, n.preset[k].name, sizeof n.preset[k].name);
    }
    return true;
}

/* the texts of a language m3pfix brings (resources/m3pfix-player-<code>.txt), one "== <module>" section per file of
 * a language folder */
typedef struct { char name[32]; char *text; size_t len; char md5[33]; } HuModule;
enum { HU_MAX_MODULES = 40 };

static int hu_modules(char *bundle, HuModule *mods)
{
    int n = 0;
    for (char *line = bundle, *next; line && *line; line = next) {
        next = strchr(line, '\n');
        if (next) *next++ = 0;
        size_t len = strlen(line);
        if (len && line[len - 1] == '\r') line[--len] = 0;
        if (!strncmp(line, "== ", 3)) {
            if (n == HU_MAX_MODULES) return -1;
            snprintf(mods[n].name, sizeof mods[n].name, "%s", line + 3);
            mods[n].text = calloc(1, strlen(next ? next : "") + 2);
            mods[n].len = 0;
            n++;
        } else if (n && len && line[0] != '#') {
            memcpy(mods[n - 1].text + mods[n - 1].len, line, len);
            mods[n - 1].len += len;
            mods[n - 1].text[mods[n - 1].len++] = '\n';
        }
    }
    for (int i = 0; i < n; i++) md5_hex((unsigned char *)mods[i].text, mods[i].len, mods[i].md5);
    return n;
}

static bool script_full; /* sappend ran out of room: the script is cut and must not run */

static void sappend(char *buf, size_t size, const char *fmt, ...)
{
    size_t used = strlen(buf);
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf + used, size - used, fmt, ap);
    va_end(ap);
    if (n < 0 || (size_t)n >= size - used) script_full = true;
}

/* Push the folder of a language m3pfix brings to /tmp/m3pfix_lang_<code> (checked file by file on the player). */
static bool push_bundle(const char *code, char *err, int err_size)
{
    size_t n = 0;
    char res[64], dir[64], cmd[200];
    snprintf(res, sizeof res, "m3pfix-player-%s.txt", code);
    snprintf(dir, sizeof dir, "/tmp/m3pfix_lang_%s", code);
    char *bundle = (char *)res_load(res, &n, NULL);
    if (!bundle) { snprintf(err, err_size, "%s is missing from m3pfix", res); return false; }
    HuModule mods[HU_MAX_MODULES];
    int k = hu_modules(bundle, mods);
    free(bundle);
    if (k <= 0) { snprintf(err, err_size, "%s is damaged", res); return false; }
    char out[256], path[96];
    static char check[8192];
    int rc;
    snprintf(cmd, sizeof cmd, "rm -rf %s && mkdir -p %s && echo OK", dir, dir);
    bool ok = dev_shell(cmd, out, sizeof out, &rc, err, err_size) && strstr(out, "OK");
    check[0] = 0;
    for (int i = 0; i < k && ok; i++) {
        snprintf(path, sizeof path, "%s/%.31s", dir, mods[i].name);
        ok = dev_push((unsigned char *)mods[i].text, mods[i].len, path, err, err_size);
        sappend(check, sizeof check, "[ \"$(md5sum %s | cut -d' ' -f1)\" = %s ] || echo BAD; ", path, mods[i].md5);
    }
    if (ok) {
        static char res[1024];
        /* dev_shell appends "; echo ...": the command must not end in ";" (sh: "unexpected ;") */
        size_t n = strlen(check);
        while (n && (check[n - 1] == ' ' || check[n - 1] == ';')) check[--n] = 0;
        ok = dev_shell(check, res, sizeof res, &rc, err, err_size) && !strstr(res, "BAD");
        if (!ok && !err[0]) snprintf(err, err_size, "the %s texts arrived damaged", code);
    }
    for (int i = 0; i < k; i++) free(mods[i].text);
    return ok;
}

/* The shell script that writes an assignment on the player (run with the player stopped); /tmp/m3pfix_lang_<code>
 * holds the folder of each language of the assignment that m3pfix brings. Prints DONE when everything is in place, SAME when nothing was to do,
 * "ERR ..." otherwise (a folder not yet replaced is unchanged). */
void slots_script(const LangSlots s, const EqSet *eq, char *script, size_t size)
{
    bool names = eq && !eq_names_factory(eq);
    bool factory = slots_is_factory(s) && !names;
    script_full = false;
    script[0] = 0;
    sappend(script, size,
            "L=" LANG_DIR "; M=" SLOT_DIR "\n"
            /* a failure puts back a folder a swap had moved aside, and drops the new folders not yet in place */
            "fail() { echo \"ERR $1\"; for d in $L/*.old; do [ -d \"$d\" ] || continue; f=${d%%.old}; [ -d $f ] || mv $d $f; done; "
            "for d in $L/*.new; do rm -rf \"$d\"; done; sync; exit 1; }\n"
            /* a run stopped between the two renames of a swap left the folder as X.old: put it back first */
            "for d in $L/*.old; do [ -d \"$d\" ] || continue; f=${d%%.old}; [ -d $f ] && rm -rf $d || mv $d $f; done\n"
            "for d in $L/*.new; do [ -d \"$d\" ] && rm -rf \"$d\"; done\n"
            "[ \"$(df -k " RES " | tail -1 | awk '{print $4}')\" -gt 1500 ] || fail 'not enough room on the player'\n");
    if (factory) {
        sappend(script, size,
                "[ -d $M/orig ] || { echo SAME; exit 0; }\n"
                "for f in");
        for (int i = 0; i < SLOT_COUNT; i++) sappend(script, size, " %s", FOLDER[i]);
        sappend(script, size, "; do\n"
                "  [ -d $M/orig/$f ] || fail \"no copy of $f\"\n"
                "  rm -rf $L/$f.new; cp -r $M/orig/$f $L/$f.new || fail \"copy of $f\"\n"
                "done\n");
    } else {
        /* the factory folders, once: copied, then checked file by file */
        sappend(script, size,
                "if [ ! -d $M/orig ]; then\n"
                "  [ \"$(df -k " RES " | tail -1 | awk '{print $4}')\" -gt 3000 ] || fail 'not enough room on the player'\n"
                "  rm -rf $M/orig.new; mkdir -p $M && cp -r $L $M/orig.new || fail 'copy of the factory folders'\n"
                "  for f in $L/*/*; do r=${f#$L/}; [ \"$(md5sum < $f)\" = \"$(md5sum < $M/orig.new/$r)\" ] || fail \"copy of $r\"; done\n"
                "  sync; mv $M/orig.new $M/orig || fail 'copy of the factory folders'\n"
                "fi\n");
        /* the labels of the list: in every folder's sysset, each slot's key gets the name of its language */
        sappend(script, size, "cat > /tmp/m3pfix_labels.sed <<'EOF'\n");
        for (int j = 0; j < SLOT_COUNT; j++)
            sappend(script, size, "s|^\"%s\":\".*\"$|\"%s\":\"%s\"|\n", FOLDER[j], FOLDER[j], slot_language(s[j])->native);
        sappend(script, size, "EOF\ncat > /tmp/m3pfix_labels.txt <<'EOF'\n");
        for (int j = 0; j < SLOT_COUNT; j++)
            sappend(script, size, "\"%s\":\"%s\"\n", FOLDER[j], slot_language(s[j])->native);
        sappend(script, size, "EOF\n");
        for (int i = 0; i < SLOT_COUNT; i++) {
            const SlotLanguage *l = slot_language(s[i]);
            sappend(script, size, "rm -rf $L/%s.new; cp -r %s%s $L/%s.new || fail 'copy for %s'\n",
                    FOLDER[i], l && l->bundled ? "/tmp/m3pfix_lang_" : "$M/orig/", s[i], FOLDER[i], FOLDER[i]);
        }
        sappend(script, size,
                "for d in $L/*.new; do\n"
                "  sed -i -f /tmp/m3pfix_labels.sed $d/sysset || fail \"labels of $d\"\n"
                "  while read -r x; do grep -qxF \"$x\" $d/sysset || fail \"label check of $d\"; done < /tmp/m3pfix_labels.txt\n"
                "done\n"
                "rm -f /tmp/m3pfix_labels.sed /tmp/m3pfix_labels.txt\n");
        if (names) {
            /* F4: the EQ presets' names; a preset without a name of its own shows the name of the factory preset it
             * came from, in each folder's own language (read from the folder's eq file before it changes) */
            sappend(script, size, "for d in $L/*.new; do\n  cp $d/eq $d/eq.src || fail \"eq of $d\"\n");
            for (int p = 0; p < EQ_PRESETS; p++) {
                const EqPreset *q = &eq->preset[p];
                if (q->name[0])
                    sappend(script, size, "  sed -i \"s|^\\\"%s\\\":\\\".*\\\"\\$|\\\"%s\\\":\\\"%s\\\"|\" $d/eq || fail 'EQ names'\n",
                            EQ_KEYS[p], EQ_KEYS[p], q->name);
                else
                    sappend(script, size,
                            "  v=$(sed -n 's/^\"%s\":\"\\(.*\\)\"$/\\1/p' $d/eq.src | head -1 | sed 's/[&|\\]/\\\\&/g')\n"
                            "  sed -i \"s|^\\\"%s\\\":\\\".*\\\"\\$|\\\"%s\\\":\\\"$v\\\"|\" $d/eq || fail 'EQ names'\n",
                            q->key, EQ_KEYS[p], EQ_KEYS[p]);
            }
            sappend(script, size, "  rm -f $d/eq.src\ndone\n");
        }
    }
    /* every new folder has the files of the English one; then each replaces its slot */
    sappend(script, size,
            "for d in $L/*.new; do for f in $L/en/*; do [ -s $d/${f##*/} ] || fail \"$d lacks ${f##*/}\"; done; done\n"
            "sync\n"
            "for d in $L/*.new; do f=${d%%.new}; rm -rf $f.old; mv $f $f.old && mv $d $f && rm -rf $f.old || fail \"swap of $f\"; done\n");
    if (factory)
        sappend(script, size,
                "for f in $M/orig/*/*; do r=${f#$M/orig/}; [ \"$(md5sum < $f)\" = \"$(md5sum < $L/$r)\" ] || fail \"check of $r\"; done\n"
                "rm -rf $M\n");
    else {
        sappend(script, size, "echo '");
        for (int i = 0; i < SLOT_COUNT; i++) sappend(script, size, "%s%s", i ? " " : "", s[i]);
        sappend(script, size, "' > $M/slots.new && mv $M/slots.new $M/slots || fail 'the list file'\n");
        if (names) {
            sappend(script, size, "cat > $M/eq.new <<'EOF'\n");
            for (int p = 0; p < EQ_PRESETS; p++) sappend(script, size, "%s|%s\n", eq->preset[p].key, eq->preset[p].name);
            sappend(script, size, "EOF\nmv $M/eq.new $M/eq || fail 'the EQ names file'\n");
        } else sappend(script, size, "rm -f $M/eq\n");
    }
    sappend(script, size, "sync\necho DONE\n");
}

/* Write the folders of a list (and the EQ names) with the player stopped, and read the list back. */
static bool write_folders(const LangSlots s, const EqSet *eq, LogFn log)
{
    char err[512];
    static char out[4096], script[24576];
    int rc;
    err[0] = 0;
    for (int i = 0; i < SLOT_COUNT; i++) {
        const SlotLanguage *l = slot_language(s[i]);
        if (l && l->bundled && !push_bundle(l->code, err, sizeof err)) {
            logf_(log, "ERROR: %s; the language folders were not changed.", err);
            return false;
        }
    }
    slots_script(s, eq, script, sizeof script);
    if (script_full) { log("ERROR: the language list script is too long (an m3pfix bug); nothing was written."); return false; }
    if (!dev_push((unsigned char *)script, strlen(script), "/tmp/m3pfix_slots.sh", err, sizeof err)) {
        logf_(log, "ERROR: %s; the language folders were not changed.", err);
        return false;
    }
    bool ok = dev_shell("sh /tmp/m3pfix_slots.sh; rm -rf /tmp/m3pfix_slots.sh /tmp/m3pfix_lang_*", out, sizeof out, &rc,
                        err, sizeof err) && (strstr(out, "DONE") || strstr(out, "SAME"));
    if (!ok) {
        logf_(log, "ERROR: the language folders were not written: %s%s (the folders that were not replaced are unchanged)", out, err);
        return false;
    }
    LangSlots back;
    EqSet names;
    ok = slots_read(back, err, sizeof err) && slots_equal(back, s);
    if (ok && eq) {
        ok = eq_names_read(&names, err, sizeof err) && eq_names_equal(&names, eq);
        if (!ok) logf_(log, "ERROR: the EQ names did not read back as written%s%s", err[0] ? ": " : "", err);
    } else if (!ok) logf_(log, "ERROR: the language list did not read back as written%s%s", err[0] ? ": " : "", err);
    if (ok) log("The player's language folders are written.");
    return ok;
}

bool lang_stop_player(LogFn log)
{
    char err[512], out[256];
    int rc;
    err[0] = 0;
    if (!dev_shell("pidof player >/dev/null && echo RUNNING || echo STOPPED", out, sizeof out, &rc, err, sizeof err)) {
        logf_(log, "ERROR: %s", err);
        return false;
    }
    if (strstr(out, "STOPPED")) return true;
    char check[200];
    snprintf(check, sizeof check, "[ -f " DB " ] && [ ! -e " DB "-journal ] && [ ! -e " DB "-wal ] && echo OK");
    if (!dev_shell(check, out, sizeof out, &rc, err, sizeof err) || !strstr(out, "OK")) {
        log("ERROR: the player's database is busy or missing; nothing was written. Restart the player and try again.");
        return false;
    }
    log("Stopping the player...");
    if (!dev_shell(STOP, out, sizeof out, &rc, err, sizeof err) || !strstr(out, "STOPPED")) {
        logf_(log, "ERROR: the player did not stop (%s); nothing was written.", err[0] ? err : out);
        return false;
    }
    return true;
}

bool lang_files_write_stopped(const LangSlots s, const EqSet *eq, LogFn log)
{
    char why[200];
    if (!slots_valid(s, why, sizeof why)) { logf_(log, "ERROR: %s; nothing was written.", why); return false; }
    return write_folders(s, eq, log);
}

bool slots_set(const LangSlots s, const EqSet *eq, int value, bool *restarted, LogFn log)
{
    char err[512], why[200];
    *restarted = false;
    err[0] = 0;
    if (s && !slots_valid(s, why, sizeof why)) { logf_(log, "ERROR: %s; nothing was written.", why); return false; }
    if (value >= SLOT_COUNT) { log("ERROR: unknown language; nothing was written."); return false; }
    if (!s && value < 0) return true;
    if (!dev_init(err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    if (!lang_stop_player(log)) return false;
    bool ok = !s || write_folders(s, eq, log);
    /* the language the player starts in (a value: the place in the list) */
    if (ok && value >= 0) {
        LangSlots now;
        if (s) memcpy(now, s, sizeof now);
        else if (!slots_read(now, err, sizeof err)) slots_factory(now);
        const SlotLanguage *l = slot_language(now[value]);
        ok = write_value_stopped(value, l ? l->name : "?", log);
    }
    pp_reboot(log);
    *restarted = true;
    return ok;
}
