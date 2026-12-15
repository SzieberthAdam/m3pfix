/* Device backend that drives adb.exe. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "adb.h"
#include "device_backends.h"

static char g_adb[MAX_PATH];

/* false if the temp folder's path is too long for a file name in it */
static bool temp_path(char *out, int size, const char *name)
{
    char dir[MAX_PATH];
    GetTempPathA(MAX_PATH, dir);
    int n = snprintf(out, size, "%sm3pfix_%lu_%s", dir, (unsigned long)GetCurrentProcessId(), name);
    return n >= 0 && n < size;
}

bool ax_init(char *err, int err_size)
{
    if (!adb_locate(g_adb, sizeof g_adb)) {
        snprintf(err, err_size, "adb.exe not found (put it next to m3pfix.exe or on PATH)");
        return false;
    }
    char out[4096];
    if (adb_run(g_adb, "start-server", out, sizeof out) != 0) {
        snprintf(err, err_size, "adb start-server failed: %s", out);
        return false;
    }
    return true;
}

bool ax_present(void)
{
    if (!g_adb[0] && !adb_locate(g_adb, sizeof g_adb)) return false;
    char out[2048];
    if (adb_run(g_adb, "devices", out, sizeof out) != 0) return false;
    return strstr(out, "\tdevice") != NULL;
}

bool ax_shell(const char *cmd, char *out, int out_size, int *rc, char *err, int err_size)
{
    /* adb shell (protocol v1 on this device) does not return the exit code: append a marker */
    static char args[8192];
    static char buf[65536];
    char quoted[6000];
    int q = 0;
    for (const char *p = cmd; *p && q < (int)sizeof quoted - 8; p++) {
        if (*p == '"' || *p == '\\') quoted[q++] = '\\';
        quoted[q++] = *p;
    }
    quoted[q] = 0;
    snprintf(args, sizeof args, "shell \"%s; echo __M3PFIX_RC=$?\"", quoted);
    int code = adb_run(g_adb, args, buf, sizeof buf);
    if (code != 0) {
        snprintf(err, err_size, "adb shell failed (%d): %.300s", code, buf);
        return false;
    }
    char *m = strstr(buf, "__M3PFIX_RC=");
    if (!m) {
        snprintf(err, err_size, "no exit status from device: %.300s", buf);
        return false;
    }
    *rc = atoi(m + 9);
    *m = 0;
    snprintf(out, out_size, "%s", buf);
    return true;
}

bool ax_pull(const char *remote, unsigned char **data, size_t *len, char *err, int err_size)
{
    char local[MAX_PATH], args[1024], out[4096];
    if (!temp_path(local, sizeof local, "pull.bin")) {
        snprintf(err, err_size, "the temp folder's path is too long");
        return false;
    }
    snprintf(args, sizeof args, "pull \"%s\" \"%s\"", remote, local);
    if (adb_run(g_adb, args, out, sizeof out) != 0) {
        snprintf(err, err_size, "adb pull %s failed: %.300s", remote, out);
        return false;
    }
    FILE *f = fopen(local, "rb");
    if (!f) {
        snprintf(err, err_size, "cannot open pulled file");
        return false;
    }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    *data = malloc(n > 0 ? n : 1);
    *len = fread(*data, 1, n, f);
    fclose(f);
    DeleteFileA(local);
    if ((long)*len != n) {
        free(*data);
        snprintf(err, err_size, "short read of pulled file");
        return false;
    }
    return true;
}

bool ax_push(const unsigned char *data, size_t len, const char *remote, char *err, int err_size)
{
    char local[MAX_PATH], args[1024], out[4096];
    if (!temp_path(local, sizeof local, "push.bin")) {
        snprintf(err, err_size, "the temp folder's path is too long");
        return false;
    }
    FILE *f = fopen(local, "wb");
    if (!f || fwrite(data, 1, len, f) != len) {
        if (f) fclose(f);
        snprintf(err, err_size, "cannot write temp file");
        return false;
    }
    fclose(f);
    snprintf(args, sizeof args, "push \"%s\" \"%s\"", local, remote);
    int code = adb_run(g_adb, args, out, sizeof out);
    DeleteFileA(local);
    if (code != 0) {
        snprintf(err, err_size, "adb push %s failed: %.300s", remote, out);
        return false;
    }
    return true;
}
