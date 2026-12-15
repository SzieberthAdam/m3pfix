#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wininet.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "device.h"
#include "firmware.h"
#include "md5.h"
#include "resources.h"

/* The official, FiiO-signed FW1.1.1 package (recovery checks its signature; m3pfix only copies it). */
#define FW111_ZIP_MD5 "f23e26c64c076cd9744bd2c93a1245a3"
#define FW111_ZIP_SIZE 59480433u

static void logf_(LogFn log, const char *fmt, ...)
{
    char line[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    log(line);
}

static void local_zip_path(char *out, int size)
{
    char dir[600];
    pp_data_dir(dir, sizeof dir, "firmware");
    snprintf(out, size, "%s\\M3Pro.zip", dir);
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

bool fw_store_zip(const char *dropped, LogFn log)
{
    size_t len;
    unsigned char *b = read_file(dropped, &len);
    if (!b) { logf_(log, "ERROR: cannot read %s", dropped); return false; }
    char h[33];
    md5_hex(b, len, h);
    if (len != FW111_ZIP_SIZE || strcmp(h, FW111_ZIP_MD5) != 0) {
        free(b);
        logf_(log, "ERROR: %s is not the official FW1.1.1 M3Pro.zip (MD5 %s).", dropped, h);
        return false;
    }
    char path[700];
    local_zip_path(path, sizeof path);
    FILE *f = fopen(path, "wb");
    bool ok = f && fwrite(b, 1, len, f) == len;
    if (f && fclose(f) != 0) ok = false;
    free(b);
    if (!ok) { logf_(log, "ERROR: cannot write %s", path); return false; }
    logf_(log, "Official FW1.1.1 package stored in %s.", path);
    return true;
}

/* ---- download (the URL list is m3pfix-firmware-urls.txt next to m3pfix.exe) ---- */

#define URL_FILE "m3pfix-firmware-urls.txt"
/* last resort if neither the file nor the built-in resource gives an address (the same lines as resources/) */
static const char *const BUILTIN_URLS[] = {
    "https://fiio-firmware.fiio.net/M3Pro/1.1.1/M3Pro.zip",
    "http://fiio-firmware.fiio.net/M3Pro/1.1.1/M3Pro.zip",
    "http://fiio-firmware.oss-us-west-1.aliyuncs.com/M3Pro/1.1.1/M3Pro.zip",
    "https://drive.usercontent.google.com/download?id=1obllupJgYJ4dQ9hD5hfK-Ia9RMWr9vtU&export=download&confirm=t",
    "https://web.archive.org/web/20230102194613id_/http://fiio-firmware.fiio.net/M3Pro/1.1.1/M3Pro.zip",
};

static bool kept_zip_ok(const char *path)
{
    size_t len;
    unsigned char *b = read_file(path, &len);
    char h[33] = "";
    if (b) md5_hex(b, len, h);
    free(b);
    return b && len == FW111_ZIP_SIZE && strcmp(h, FW111_ZIP_MD5) == 0;
}

/* Download url into path; false (and the reason in err) on any network or file error. */
static bool http_get(HINTERNET net, const char *url, const char *path, LogFn log, char *err, int err_size)
{
    HINTERNET h = InternetOpenUrlA(net, url, NULL, 0,
                                   INTERNET_FLAG_RELOAD | INTERNET_FLAG_NO_CACHE_WRITE | INTERNET_FLAG_NO_UI, 0);
    if (!h) { snprintf(err, err_size, "cannot connect (error %lu)", GetLastError()); return false; }
    DWORD status = 0, sz = sizeof status;
    HttpQueryInfoA(h, HTTP_QUERY_STATUS_CODE | HTTP_QUERY_FLAG_NUMBER, &status, &sz, NULL);
    if (status != 0 && status != 200) {
        InternetCloseHandle(h);
        snprintf(err, err_size, "HTTP %lu", status);
        return false;
    }
    FILE *f = fopen(path, "wb");
    if (!f) { InternetCloseHandle(h); snprintf(err, err_size, "cannot write %.250s", path); return false; }
    static unsigned char buf[65536];
    unsigned long long total = 0, next_log = 10u << 20;
    bool ok = true;
    for (;;) {
        DWORD got = 0;
        if (!InternetReadFile(h, buf, sizeof buf, &got)) {
            snprintf(err, err_size, "download broke off (error %lu)", GetLastError());
            ok = false;
            break;
        }
        if (got == 0) break;
        if (fwrite(buf, 1, got, f) != got) { snprintf(err, err_size, "cannot write %.250s", path); ok = false; break; }
        total += got;
        if (total > FW111_ZIP_SIZE) { snprintf(err, err_size, "the file is larger than the FW1.1.1 package"); ok = false; break; }
        if (total >= next_log) {
            logf_(log, "  %llu of 57 MB...", total >> 20);
            next_log += 10u << 20;
        }
    }
    if (fclose(f) != 0) ok = false;
    InternetCloseHandle(h);
    return ok;
}

bool fw_download(LogFn log)
{
    char path[700], part[720];
    local_zip_path(path, sizeof path);
    if (kept_zip_ok(path)) {
        logf_(log, "The official FW1.1.1 package is already kept in %s.", path);
        return true;
    }
    snprintf(part, sizeof part, "%s.part", path);

    /* the URL list: the file next to m3pfix.exe, else the copy built into it (resources/), else the fallback above */
    static char lines[64][1024];
    int n = 0;
    bool from_file = false;
    unsigned char *text = res_load(URL_FILE, NULL, &from_file);
    if (text) {
        for (char *s = (char *)text; s && *s && n < 64;) {
            char *end = s + strcspn(s, "\r\n");
            char *next = *end ? end + 1 : NULL;
            *end = 0;
            while (*s == ' ' || *s == '\t') s++;
            if (*s && *s != '#') snprintf(lines[n++], sizeof lines[0], "%s", s);
            s = next;
        }
        free(text);
    }
    if (n == 0) {
        for (int i = 0; i < (int)(sizeof BUILTIN_URLS / sizeof BUILTIN_URLS[0]); i++)
            snprintf(lines[n++], sizeof lines[0], "%s", BUILTIN_URLS[i]);
        from_file = false;
    }
    logf_(log, "Downloading FW1.1.1 (M3Pro.zip, 57 MB): %d address(es) from %s.", n,
          from_file ? URL_FILE " next to m3pfix.exe" : "the list built into m3pfix.exe");

    HINTERNET net = InternetOpenA("m3pfix", INTERNET_OPEN_TYPE_PRECONFIG, NULL, NULL, 0);
    if (!net) { logf_(log, "ERROR: cannot start the download (error %lu).", GetLastError()); return false; }
    bool ok = false;
    for (int i = 0; i < n && !ok; i++) {
        char err[300] = "";
        logf_(log, "Trying %s", lines[i]);
        if (!http_get(net, lines[i], part, log, err, sizeof err)) {
            logf_(log, "  failed: %s", err);
        } else if (!kept_zip_ok(part)) {
            log("  failed: the file is not the official FW1.1.1 package (size or MD5 differs).");
        } else {
            DeleteFileA(path);
            ok = MoveFileA(part, path) != 0;
            if (!ok) logf_(log, "  failed: cannot rename it to %s", path);
        }
        DeleteFileA(part);
    }
    InternetCloseHandle(net);
    if (ok) logf_(log, "Official FW1.1.1 package downloaded and checked (MD5 %s), kept in %s.", FW111_ZIP_MD5, path);
    else log("ERROR: FW1.1.1 could not be downloaded from any address; drag FiiO's M3Pro.zip onto this window instead.");
    return ok;
}

bool fw_copy_to_player(LogFn log)
{
    char out[512], err[512];
    int rc;
    if (!dev_shell("grep -q ' /mnt/sd_0 ' /proc/mounts && echo MOUNTED; md5sum /mnt/sd_0/M3Pro.zip 2>/dev/null",
                   out, sizeof out, &rc, err, sizeof err)) {
        logf_(log, "ERROR: %s", err);
        return false;
    }
    if (!strstr(out, "MOUNTED")) {
        log("ERROR: the SD card is not mounted on the player (it may be shared with the PC as a drive): "
            "leave the USB screen on the player and try again.");
        return false;
    }
    if (strstr(out, FW111_ZIP_MD5)) {
        log("The FW1.1.1 update (M3Pro.zip) is already on the SD card. On the player: Settings > System updates.");
        return true;
    }
    char path[700];
    local_zip_path(path, sizeof path);
    if (!kept_zip_ok(path) && !fw_download(log)) return false;
    size_t len;
    unsigned char *b = read_file(path, &len);
    char h[33] = "";
    if (b) md5_hex(b, len, h);
    if (!b || len != FW111_ZIP_SIZE || strcmp(h, FW111_ZIP_MD5) != 0) {
        free(b);
        logf_(log, "ERROR: no official FW1.1.1 package yet: drag FiiO's M3Pro.zip (FW1.1.1) onto this window "
                   "once, and m3pfix keeps a copy in %s.", path);
        return false;
    }
    log("Copying M3Pro.zip (57 MB) to the SD card, this takes a while...");
    bool ok = dev_push(b, len, "/mnt/sd_0/.M3Pro.zip.m3pfix", err, sizeof err);
    free(b);
    if (!ok) {
        logf_(log, "ERROR: %s", err);
        dev_shell("rm -f /mnt/sd_0/.M3Pro.zip.m3pfix", out, sizeof out, &rc, err, sizeof err);
        return false;
    }
    char cmd[400];
    snprintf(cmd, sizeof cmd,
             "[ \"$(md5sum /mnt/sd_0/.M3Pro.zip.m3pfix | cut -d' ' -f1)\" = %s ] && "
             "mv -f /mnt/sd_0/.M3Pro.zip.m3pfix /mnt/sd_0/M3Pro.zip && sync && echo DONE; "
             "rm -f /mnt/sd_0/.M3Pro.zip.m3pfix", FW111_ZIP_MD5);
    if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err) || !strstr(out, "DONE")) {
        logf_(log, "ERROR: the copy on the SD card did not check out; nothing was left there. %s", err);
        return false;
    }
    log("FW1.1.1 update copied to the SD card. On the player: Settings > System updates (keep it charged; "
        "the update takes several minutes).");
    return true;
}
