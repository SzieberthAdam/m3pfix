#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "zipw.h"

/* from raylib (rcore.c); declared here to keep raylib.h out of Windows-API code */
unsigned char *CompressData(const unsigned char *data, int dataSize, int *compDataSize);
void MemFree(void *ptr);

typedef struct {
    char name[128];
    unsigned crc, csize, usize, offset;
    unsigned short method;
} Entry;

struct ZipW {
    FILE *f;
    Entry e[64];
    int n;
    bool failed;
    unsigned short dtime, ddate;
};

unsigned int crc32_buf(const void *data, size_t len)
{
    static unsigned table[256];
    static int init;
    if (!init) {
        for (unsigned i = 0; i < 256; i++) {
            unsigned c = i;
            for (int k = 0; k < 8; k++) c = (c & 1) ? 0xedb88320u ^ (c >> 1) : c >> 1;
            table[i] = c;
        }
        init = 1;
    }
    unsigned c = 0xffffffffu;
    const unsigned char *p = data;
    for (size_t i = 0; i < len; i++) c = table[(c ^ p[i]) & 0xff] ^ (c >> 8);
    return c ^ 0xffffffffu;
}

static void w16(ZipW *z, unsigned v) { unsigned char b[2] = {v & 0xff, (v >> 8) & 0xff}; if (fwrite(b, 1, 2, z->f) != 2) z->failed = true; }
static void w32(ZipW *z, unsigned v) { w16(z, v & 0xffff); w16(z, v >> 16); }
static void wraw(ZipW *z, const void *p, size_t n) { if (n && fwrite(p, 1, n, z->f) != n) z->failed = true; }

ZipW *zipw_open(const char *path)
{
    ZipW *z = calloc(1, sizeof *z);
    z->f = fopen(path, "wb");
    if (!z->f) { free(z); return NULL; }
    time_t now = time(NULL);
    struct tm *t = localtime(&now);
    z->dtime = (unsigned short)((t->tm_hour << 11) | (t->tm_min << 5) | (t->tm_sec / 2));
    z->ddate = (unsigned short)(((t->tm_year - 80) << 9) | ((t->tm_mon + 1) << 5) | t->tm_mday);
    return z;
}

bool zipw_add(ZipW *z, const char *name, const void *data, size_t len)
{
    if (z->n >= 64 || len > 0x7fffffff) return false;
    Entry *e = &z->e[z->n++];
    snprintf(e->name, sizeof e->name, "%s", name);
    e->crc = crc32_buf(data, len);
    e->usize = (unsigned)len;
    e->offset = (unsigned)ftell(z->f);
    int clen = 0;
    unsigned char *comp = len ? CompressData(data, (int)len, &clen) : NULL;
    const void *out = data;
    e->method = 0;
    e->csize = (unsigned)len;
    if (comp && clen > 0 && (size_t)clen < len) {
        out = comp;
        e->method = 8;
        e->csize = (unsigned)clen;
    }
    size_t nl = strlen(e->name);
    w32(z, 0x04034b50); w16(z, 20); w16(z, 0); w16(z, e->method); w16(z, z->dtime); w16(z, z->ddate);
    w32(z, e->crc); w32(z, e->csize); w32(z, e->usize); w16(z, (unsigned)nl); w16(z, 0);
    wraw(z, e->name, nl);
    wraw(z, out, e->csize);
    if (comp) MemFree(comp);
    return !z->failed;
}

bool zipw_close(ZipW *z)
{
    unsigned cd = (unsigned)ftell(z->f);
    for (int i = 0; i < z->n; i++) {
        Entry *e = &z->e[i];
        size_t nl = strlen(e->name);
        w32(z, 0x02014b50); w16(z, 20); w16(z, 20); w16(z, 0); w16(z, e->method); w16(z, z->dtime); w16(z, z->ddate);
        w32(z, e->crc); w32(z, e->csize); w32(z, e->usize); w16(z, (unsigned)nl); w16(z, 0); w16(z, 0);
        w16(z, 0); w16(z, 0); w32(z, 0); w32(z, e->offset);
        wraw(z, e->name, nl);
    }
    unsigned cdsize = (unsigned)ftell(z->f) - cd;
    w32(z, 0x06054b50); w16(z, 0); w16(z, 0); w16(z, z->n); w16(z, z->n); w32(z, cdsize); w32(z, cd); w16(z, 0);
    bool ok = !z->failed && fclose(z->f) == 0;
    free(z);
    return ok;
}
