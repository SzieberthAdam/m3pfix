#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "resources.h"

/* file name in resources/ -> resource name in src/m3pfix.rc (keep the two lists in step) */
static const struct { const char *file, *res; } BUILT_IN[] = {
    {"m3pfix-firmware-urls.txt", "FIRMWARE_URLS"},
    {"m3pfix-cover-too-large.png", "COVER_TOO_LARGE"},
};

void res_exe_dir(char *out, int size)
{
    char exe[MAX_PATH];
    DWORD n = GetModuleFileNameA(NULL, exe, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) exe[0] = 0;
    char *slash = strrchr(exe, '\\');
    if (slash) slash[1] = 0;
    else exe[0] = 0;
    snprintf(out, size, "%s", exe);
}

static unsigned char *copy_nul(const void *data, size_t n, size_t *len)
{
    unsigned char *b = malloc(n + 1);
    if (!b) return NULL;
    memcpy(b, data, n);
    b[n] = 0;
    if (len) *len = n;
    return b;
}

unsigned char *res_load(const char *name, size_t *len, bool *from_file)
{
    if (from_file) *from_file = false;
    char dir[MAX_PATH], path[MAX_PATH + 128];
    res_exe_dir(dir, sizeof dir);
    snprintf(path, sizeof path, "%s%s", dir, name);
    FILE *f = fopen(path, "rb");
    if (f) {                                                   /* the file next to m3pfix.exe wins */
        fseek(f, 0, SEEK_END);
        long n = ftell(f);
        fseek(f, 0, SEEK_SET);
        unsigned char *b = n >= 0 ? malloc((size_t)n + 1) : NULL;
        if (b && fread(b, 1, (size_t)n, f) == (size_t)n) {
            fclose(f);
            b[n] = 0;
            if (len) *len = (size_t)n;
            if (from_file) *from_file = true;
            return b;
        }
        free(b);
        fclose(f);
    }
    for (size_t i = 0; i < sizeof BUILT_IN / sizeof BUILT_IN[0]; i++) {
        if (_stricmp(name, BUILT_IN[i].file) != 0) continue;
        HRSRC r = FindResourceA(NULL, BUILT_IN[i].res, MAKEINTRESOURCEA(10)); /* RT_RCDATA */
        HGLOBAL g = r ? LoadResource(NULL, r) : NULL;
        const void *p = g ? LockResource(g) : NULL;
        if (p) return copy_nul(p, SizeofResource(NULL, r), len);
    }
    return NULL;
}
