#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "device.h"
#include "language.h"
#include "md5.h"

#define DB "/data/userfs/song.db"
#define TMP_PAGE "/tmp/m3pfix_db_page"

const Language LANGUAGES[LANG_COUNT] = {
    {0, "zh_CN", "Chinese (Simplified)"}, {1, "zh_TW", "Chinese (Traditional)"}, {2, "en", "English"},
    {5, "ja", "Japanese"}, {6, "ko", "Korean"}, {3, "fr", "French"}, {4, "de", "German"},
    {8, "es", "Spanish"}, {9, "th", "Thai"}, {7, "ru", "Russian"}, {10, "it", "Italian"},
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

/* Find a table's root page in sqlite_master, which must fit on page 1 (a leaf). */
static bool root_page(const unsigned char *p1, const DbInfo *d, const char *table, unsigned long *root,
                      char *err, int err_size)
{
    const unsigned char *h = p1 + 100, *end = p1 + d->usable;
    if (h[0] != 0x0d) { snprintf(err, err_size, "song.db: the schema spans more than one page (not supported)"); return false; }
    unsigned cells = be16(h + 3);
    unsigned long X = d->usable - 35, M = (d->usable - 12) * 32 / 255 - 23;
    for (unsigned c = 0; c < cells; c++) {
        unsigned off = be16(h + 8 + 2 * c);
        if (off >= d->usable) break;
        const unsigned char *q = p1 + off;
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
    if (!root_page(lp->p1, &lp->d, "LANGUAGE", &lp->root, err, err_size)) return false;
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

bool lang_patch_image(unsigned char *db, size_t len, int value, char *err, int err_size)
{
    LangPages lp;
    memset(&lp, 0, sizeof lp);
    err[0] = 0;
    if (!db_info(db, len, &lp.d, err, err_size)) return false;
    unsigned ps = lp.d.page_size;
    if (len < ps || !root_page(db, &lp.d, "LANGUAGE", &lp.root, err, err_size)) return false;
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
    /* read after the stop, so the pages cannot change under us */
    LangPages lp;
    bool ok = load_pages(&lp, err, sizeof err);
    if (ok && lp.value == value) {
        logf_(log, "The player is already set to %s.", l->name);
    } else if (ok) {
        err[0] = 0;
        ok = rebuild(&lp, value, err, sizeof err) &&
             put_page(lp.pg, lp.d.page_size, lp.root, err, sizeof err) &&
             put_page(lp.p1, lp.d.page_size, 1, err, sizeof err);
        if (ok) {
            int check_value = -1;
            ok = lang_read(&check_value, err, sizeof err) && check_value == value;
            if (ok) logf_(log, "Language set to %s; the player restarts in it.", l->name);
        }
        if (!ok) logf_(log, "ERROR: the language could not be written: %s", err);
    } else {
        logf_(log, "ERROR: %s; nothing was written.", err);
    }
    free_pages(&lp);
    /* the player was stopped: always start it again */
    pp_reboot(log);
    return ok;
}
