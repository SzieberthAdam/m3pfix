#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "device.h"
#include "font.h"
#include "md5.h"

#define DEV_FONT "/data/m3pfix_font.ttf"
#define DEV_CFG "/etc/MiniGUI.cfg"
#define DEV_FACTORY_FONT "/usr/share/minigui/res/font/msyh.ttf"

static void logf_(LogFn log, const char *fmt, ...)
{
    char line[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    log(line);
}

static unsigned be16(const unsigned char *p) { return (unsigned)p[0] << 8 | p[1]; }
static unsigned long be32(const unsigned char *p)
{
    return (unsigned long)p[0] << 24 | (unsigned long)p[1] << 16 | (unsigned long)p[2] << 8 | p[3];
}

/* find a table; returns its offset and length, or 0 */
static size_t find_table(const unsigned char *d, size_t len, const char *tag, size_t *tlen)
{
    unsigned n = be16(d + 4);
    for (unsigned i = 0; i < n; i++) {
        const unsigned char *r = d + 12 + 16 * i;
        if (12 + 16 * (size_t)(i + 1) > len) return 0;
        if (memcmp(r, tag, 4) == 0) {
            size_t off = be32(r + 8), l = be32(r + 12);
            if (off >= len || l > len - off) return 0;
            *tlen = l;
            return off;
        }
    }
    return 0;
}

typedef struct {
    const unsigned char *t; /* the chosen cmap subtable */
    size_t len;
    int format;             /* 4 or 12 */
} Cmap;

static bool cmap_has(const Cmap *c, unsigned long cp)
{
    const unsigned char *t = c->t;
    if (c->format == 12) {
        unsigned long n = be32(t + 12);
        if (16 + n * 12 > c->len) return false;
        for (unsigned long i = 0; i < n; i++) {
            const unsigned char *g = t + 16 + i * 12;
            if (cp >= be32(g) && cp <= be32(g + 4)) return be32(g + 8) + (cp - be32(g)) != 0;
        }
        return false;
    }
    if (cp > 0xFFFF) return false;
    unsigned segs = be16(t + 6) / 2;
    if (16 + (size_t)segs * 8 > c->len) return false;
    const unsigned char *end = t + 14, *start = end + segs * 2 + 2, *delta = start + segs * 2, *ro = delta + segs * 2;
    for (unsigned i = 0; i < segs; i++) {
        if (cp > be16(end + 2 * i)) continue;
        unsigned s = be16(start + 2 * i);
        if (cp < s) return false;
        unsigned r = be16(ro + 2 * i), g;
        if (r == 0) g = (cp + be16(delta + 2 * i)) & 0xFFFF;
        else {
            size_t at = (size_t)(ro + 2 * i - t) + r + 2 * (cp - s);
            if (at + 2 > c->len) return false;
            g = be16(t + at);
            if (g) g = (g + be16(delta + 2 * i)) & 0xFFFF;
        }
        return g != 0;
    }
    return false;
}

static int count(const Cmap *c, const unsigned long *cps, int n)
{
    int k = 0;
    for (int i = 0; i < n; i++) k += cmap_has(c, cps[i]);
    return k;
}

static void read_name(const unsigned char *d, size_t len, char *out, int size)
{
    size_t tl, off = find_table(d, len, "name", &tl);
    if (!off || tl < 6) return;
    const unsigned char *t = d + off;
    unsigned n = be16(t + 2), strs = be16(t + 4);
    for (int want = 0; want < 2; want++)
        for (unsigned i = 0; i < n; i++) {
            const unsigned char *r = t + 6 + 12 * i;
            if (6 + 12 * (size_t)(i + 1) > tl) return;
            unsigned plat = be16(r), id = be16(r + 6), l = be16(r + 8), o = be16(r + 10);
            if (id != 4 || (want == 0 && plat != 3) || (want == 1 && plat != 1)) continue;
            if ((size_t)strs + o + l > tl) continue;
            const unsigned char *s = t + strs + o;
            int k = 0;
            for (unsigned j = 0; j < l && k < size - 1; j += (plat == 3 ? 2 : 1)) {
                unsigned ch = plat == 3 ? be16(s + j) : s[j];
                out[k++] = ch >= 32 && ch < 127 ? (char)ch : '?';
            }
            out[k] = 0;
            if (k) return;
        }
}

bool font_check(const unsigned char *d, size_t len, const char *file_name, FontInfo *fi, char *err, int err_size)
{
    memset(fi, 0, sizeof *fi);
    fi->size = len;
    if (len < 12) { snprintf(err, err_size, "too short to be a font"); return false; }
    unsigned long tag = be32(d);
    if (tag == 0x74746366) { snprintf(err, err_size, "a font collection (.ttc) cannot be used: pick a single .ttf"); return false; }
    if (tag != 0x00010000 && tag != 0x74727565 && tag != 0x4F54544F) {
        snprintf(err, err_size, "not a TrueType or OpenType font");
        return false;
    }
    size_t tl;
    const char *need[] = {"cmap", "head", "hhea", "hmtx", "maxp"};
    for (int i = 0; i < 5; i++)
        if (!find_table(d, len, need[i], &tl)) { snprintf(err, err_size, "the font has no '%s' table", need[i]); return false; }
    if (!find_table(d, len, "glyf", &tl) && !find_table(d, len, "CFF ", &tl)) {
        snprintf(err, err_size, "the font has no outlines (glyf or CFF)");
        return false;
    }
    size_t cl, co = find_table(d, len, "cmap", &cl);
    const unsigned char *cm = d + co;
    Cmap best = {0}, bmp = {0};
    unsigned n = be16(cm + 2);
    for (unsigned i = 0; i < n; i++) {
        if (4 + 8 * (size_t)(i + 1) > cl) break;
        const unsigned char *r = cm + 4 + 8 * i;
        unsigned plat = be16(r), enc = be16(r + 2);
        size_t o = be32(r + 4);
        if (o + 8 > cl) continue;
        unsigned fmt = be16(cm + o);
        size_t sl = fmt == 12 ? be32(cm + o + 4) : be16(cm + o + 2);
        if (o + sl > cl) sl = cl - o;
        bool unicode = plat == 0 || (plat == 3 && (enc == 1 || enc == 10));
        if (!unicode) continue;
        if (fmt == 12 && !best.t) best = (Cmap){cm + o, sl, 12};
        if (fmt == 4 && !bmp.t) bmp = (Cmap){cm + o, sl, 4};
    }
    if (!best.t) best = bmp;
    if (!best.t) { snprintf(err, err_size, "the font has no Unicode character map"); return false; }

    static const unsigned long LATIN[] = {
        0xC1, 0xC9, 0xCD, 0xD3, 0xD6, 0x150, 0xDA, 0xDC, 0x170, 0xE1, 0xE9, 0xED, 0xF3, 0xF6, 0x151, 0xFA, 0xFC, 0x171,
        0xC4, 0xDF, 0xE4, 0xE0, 0xE2, 0xE7, 0xE8, 0xEA, 0xEB, 0xEE, 0xEF, 0xF4, 0xF9, 0xFB, 0xFF, 0x153, 0x152, 0xF1,
        0x105, 0x107, 0x119, 0x142, 0x144, 0x15B, 0x17A, 0x17C, 0x104, 0x106, 0x118, 0x141, 0x143, 0x15A, 0x179, 0x17B,
        0x10D, 0x10F, 0x11B, 0x148, 0x159, 0x161, 0x165, 0x16F, 0x17E, 0x10C, 0x10E, 0x11A, 0x147, 0x158, 0x160, 0x164,
        0x16E, 0x17D};
    static const unsigned long CJK[] = {0x7684, 0x4E00, 0x662F, 0x4E0D, 0x4E86, 0x4EBA, 0x6211, 0x5728, 0x6709, 0x4ED6,
                                        0x4E2D, 0x5927, 0x97F3, 0x4E50, 0x6B4C, 0x66F2, 0x3042, 0x3044, 0x3046, 0x304B,
                                        0x30A2, 0x30A4, 0x30AB, 0x30F3, 0xD55C, 0xAD6D, 0xC74C, 0xC545, 0xB178, 0xB798};
    unsigned long cyr[66], grk[48];
    int nc = 0, ng = 0;
    for (unsigned long c = 0x410; c <= 0x44F; c++) cyr[nc++] = c;
    cyr[nc++] = 0x401;
    cyr[nc++] = 0x451;
    for (unsigned long c = 0x391; c <= 0x3A9; c++) if (c != 0x3A2) grk[ng++] = c;
    for (unsigned long c = 0x3B1; c <= 0x3C9; c++) if (c != 0x3C2) grk[ng++] = c;
    fi->latin_total = (int)(sizeof LATIN / sizeof LATIN[0]);
    fi->latin = count(&best, LATIN, fi->latin_total);
    fi->cyrillic_total = nc;
    fi->cyrillic = count(&best, cyr, nc);
    fi->greek_total = ng;
    fi->greek = count(&best, grk, ng);
    fi->cjk_total = (int)(sizeof CJK / sizeof CJK[0]);
    fi->cjk = count(&best, CJK, fi->cjk_total);
    fi->ascii = true;
    for (unsigned long c = 0x21; c < 0x7F; c++) if (!cmap_has(&best, c)) fi->ascii = false;
    if (!fi->ascii) { snprintf(err, err_size, "the font lacks some plain ASCII letters or digits"); return false; }
    read_name(d, len, fi->name, sizeof fi->name);
    if (!fi->name[0]) snprintf(fi->name, sizeof fi->name, "%s", file_name);
    return true;
}

static void staged_path(char *out, int size)
{
    char dir[600];
    pp_data_dir(dir, sizeof dir, "font");
    snprintf(out, size, "%s\\pending.ttf", dir);
}

static unsigned char *read_file(const char *path, size_t *len)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    unsigned char *b = n > 0 ? malloc((size_t)n) : NULL;
    if (b && fread(b, 1, (size_t)n, f) != (size_t)n) { free(b); b = NULL; }
    fclose(f);
    *len = b ? (size_t)n : 0;
    return b;
}

static const char *base_name(const char *p)
{
    const char *s = strrchr(p, '\\'), *t = strrchr(p, '/');
    if (t > s) s = t;
    return s ? s + 1 : p;
}

bool font_stage(const char *dropped, FontInfo *fi, LogFn log)
{
    size_t len;
    unsigned char *b = read_file(dropped, &len);
    if (!b) { logf_(log, "ERROR: cannot read %s", dropped); return false; }
    char err[200];
    if (!font_check(b, len, base_name(dropped), fi, err, sizeof err)) {
        free(b);
        logf_(log, "ERROR: %s cannot be the player's font: %s.", base_name(dropped), err);
        return false;
    }
    char path[700];
    staged_path(path, sizeof path);
    FILE *f = fopen(path, "wb");
    bool ok = f && fwrite(b, 1, len, f) == len;
    if (f && fclose(f) != 0) ok = false;
    free(b);
    if (!ok) { logf_(log, "ERROR: cannot write %s", path); return false; }
    logf_(log, "Font '%s' (%.1f MB): accented Latin %d/%d, Cyrillic %d/%d, Greek %d/%d, Chinese/Japanese/Korean %d/%d.",
          fi->name, len / 1048576.0, fi->latin, fi->latin_total, fi->cyrillic, fi->cyrillic_total, fi->greek,
          fi->greek_total, fi->cjk, fi->cjk_total);
    return true;
}

/* sed command that points fontfile0 at a file */
#define SET_FONT(file) "sed -i 's|^fontfile0=.*|fontfile0=" file "|' " DEV_CFG
#define CLEAR_CUSTOM "rm -f " DEV_FONT " " DEV_FONT ".md5 " DEV_FONT ".new /data/m3pfix_font.boots"

bool font_install(PlayerState *st, LogFn log)
{
    char out[1024], err[512], cmd[1400];
    int rc;
    if (!st->connected) { log("ERROR: read the player first."); return false; }
    if (!st->adb_permanent) {
        log("ERROR: a custom font needs permanent ADB: its boot script holds the guard that puts the factory font "
            "back if the player does not start. Turn permanent ADB on first.");
        return false;
    }
    char path[700];
    staged_path(path, sizeof path);
    size_t len;
    unsigned char *b = read_file(path, &len);
    if (!b) { log("ERROR: drop a .ttf or .otf onto the window first."); return false; }
    /* the newest boot script carries the font guard */
    if (!pp_set_permanent_adb(st, true, log)) { free(b); return false; }
    /* back to the factory font before the old custom file goes, so no step leaves a missing font */
    if (!dev_shell("grep -q '^fontfile0=' " DEV_CFG " && { [ -f /data/m3pfix_MiniGUI.cfg.orig ] || cp " DEV_CFG
                   " /data/m3pfix_MiniGUI.cfg.orig; } && " SET_FONT(DEV_FACTORY_FONT) " && " CLEAR_CUSTOM " && sync && "
                   "df -k /data | tail -1",
                   out, sizeof out, &rc, err, sizeof err) || rc != 0) {
        free(b);
        logf_(log, "ERROR: could not prepare the player: %s %s", out, err);
        return false;
    }
    unsigned long avail_kb = 0;
    { /* busybox df: Filesystem 1K-blocks Used Available Use% Mounted */
        char *p = out;
        for (int col = 0; col < 3 && p; col++) { p = strchr(p, ' '); while (p && *p == ' ') p++; }
        if (p) avail_kb = strtoul(p, NULL, 10);
    }
    if (avail_kb < len / 1024 + 2048) {
        free(b);
        logf_(log, "ERROR: the font needs %lu KB but /data has only %lu KB free (2 MB stay free); "
                   "the player keeps the factory font.", (unsigned long)(len / 1024), avail_kb);
        return false;
    }
    logf_(log, "Copying the font (%.1f MB) to the player...", len / 1048576.0);
    char h[33];
    md5_hex(b, len, h);
    bool ok = dev_push(b, len, DEV_FONT ".new", err, sizeof err);
    free(b);
    if (!ok) {
        logf_(log, "ERROR: %s (the player keeps the factory font)", err);
        dev_shell(CLEAR_CUSTOM, out, sizeof out, &rc, err, sizeof err);
        return false;
    }
    snprintf(cmd, sizeof cmd,
             "[ \"$(md5sum " DEV_FONT ".new | cut -d' ' -f1)\" = %s ] && mv " DEV_FONT ".new " DEV_FONT " && "
             "echo %s > " DEV_FONT ".md5 && echo 0 > /data/m3pfix_font.boots && sync && " SET_FONT(DEV_FONT) " && sync && "
             "grep -q '^fontfile0=" DEV_FONT "$' " DEV_CFG " && echo DONE || { " SET_FONT(DEV_FACTORY_FONT) "; "
             CLEAR_CUSTOM "; sync; }",
             h, h);
    if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err) || !strstr(out, "DONE")) {
        logf_(log, "ERROR: the font did not check out on the player; it keeps the factory font. %s %s", out, err);
        return false;
    }
    log("Custom font installed; the player restarts with it. If it does not come up, the boot script puts the "
        "factory font back (at the third failed start or the fourth boot).");
    return pp_reboot(log);
}

bool font_factory(PlayerState *st, LogFn log)
{
    char out[512], err[512];
    int rc;
    if (!st->connected) { log("ERROR: read the player first."); return false; }
    if (!dev_shell(SET_FONT(DEV_FACTORY_FONT) " && " CLEAR_CUSTOM " && sync && grep -q '^fontfile0=" DEV_FACTORY_FONT
                   "$' " DEV_CFG " && echo DONE",
                   out, sizeof out, &rc, err, sizeof err) || !strstr(out, "DONE")) {
        logf_(log, "ERROR: could not restore the factory font: %s %s", out, err);
        return false;
    }
    log("Factory font restored; the player restarts.");
    return pp_reboot(log);
}
