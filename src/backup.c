#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "backup.h"
#include "device.h"
#include "md5.h"
#include "zipw.h"

static SRWLOCK g_lock = SRWLOCK_INIT;
static BackupProgress g_prog;

void backup_progress(BackupProgress *out)
{
    AcquireSRWLockShared(&g_lock);
    *out = g_prog;
    ReleaseSRWLockShared(&g_lock);
}

static void prog_stage(const char *stage, int part, const char *name)
{
    AcquireSRWLockExclusive(&g_lock);
    snprintf(g_prog.stage, sizeof g_prog.stage, "%s", stage);
    if (part) { g_prog.part = part; snprintf(g_prog.part_name, sizeof g_prog.part_name, "%s", name); }
    ReleaseSRWLockExclusive(&g_lock);
}

static void prog_add(unsigned long long bytes)
{
    AcquireSRWLockExclusive(&g_lock);
    g_prog.done += bytes;
    ReleaseSRWLockExclusive(&g_lock);
}

#define CHUNK_EB 32 /* erase blocks per chunk: 32 x 128 KiB = 4 MiB, well inside the 10 MiB /tmp */
#define MAX_PARTS 16

typedef struct {
    int index;
    unsigned size, erase;
    char name[32];
} Part;

static void logf_(LogFn log, const char *fmt, ...)
{
    char line[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    log(line);
}

static int parse_mtd(const char *text, Part *p)
{
    int n = 0;
    const char *s = text;
    while ((s = strstr(s, "mtd")) && n < MAX_PARTS) {
        Part q = {0};
        char name[64] = "";
        if (sscanf(s, "mtd%d: %x %x \"%63[^\"]\"", &q.index, &q.size, &q.erase, name) == 4 && q.erase) {
            snprintf(q.name, sizeof q.name, "%s", name);
            p[n++] = q;
        }
        s += 3;
    }
    return n;
}

/* read one whole partition through its read-only node, in verified chunks */
static unsigned char *read_part(const Part *p, LogFn log, bool *complete)
{
    char err[512], out[4096], cmd[512];
    int rc;
    unsigned char *buf = malloc(p->size);
    if (!buf) return NULL;
    *complete = true;
    unsigned total_eb = p->size / p->erase;
    for (unsigned eb = 0; eb < total_eb; eb += CHUNK_EB) {
        unsigned count = (total_eb - eb < CHUNK_EB) ? total_eb - eb : CHUNK_EB;
        snprintf(cmd, sizeof cmd,
                 "dd if=/dev/mtd%dro of=/tmp/m3pfix_chunk bs=%u skip=%u count=%u 2>/tmp/m3pfix_dd.err; r=$?; "
                 "md5sum /tmp/m3pfix_chunk | cut -d' ' -f1; cat /tmp/m3pfix_dd.err; (exit $r)",
                 p->index, p->erase, eb, count);
        if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err)) {
            logf_(log, "ERROR: %s", err);
            free(buf);
            return NULL;
        }
        if (rc != 0) {
            logf_(log, "WARNING: mtd%d read error at erase block %u: %.200s", p->index, eb, out);
            *complete = false;
        }
        char want[33] = "";
        sscanf(out, "%32s", want);
        unsigned char *chunk = NULL;
        size_t len = 0;
        if (!dev_pull("/tmp/m3pfix_chunk", &chunk, &len, err, sizeof err)) {
            logf_(log, "ERROR: %s", err);
            free(buf);
            return NULL;
        }
        char got[33];
        prog_add(len);
        md5_hex(chunk, len, got);
        if (len != (size_t)count * p->erase || strcmp(got, want) != 0) {
            logf_(log, "ERROR: chunk of mtd%d at block %u did not transfer intact (size %zu, md5 %s vs %s).",
                  p->index, eb, len, got, want);
            free(chunk);
            free(buf);
            return NULL;
        }
        memcpy(buf + (size_t)eb * p->erase, chunk, len);
        free(chunk);
        logf_(log, "  mtd%d (%s): %u / %u KiB", p->index, p->name, (eb + count) * (p->erase / 1024),
              p->size / 1024);
    }
    dev_shell("rm -f /tmp/m3pfix_chunk /tmp/m3pfix_dd.err", out, sizeof out, &rc, err, sizeof err);
    return buf;
}

static const char *README =
    "FiiO M3 Pro full backup made by m3pfix\r\n"
    "=======================================\r\n"
    "\r\n"
    "mtdN-<name>.bin are raw images of every NAND partition, read through the read-only\r\n"
    "/dev/mtdNro devices (main data area, no OOB/spare bytes):\r\n"
    "  uboot    - first-stage bootloader (x-loader)\r\n"
    "  kernel   - Linux kernel (uImage)\r\n"
    "  recovery - recovery system that installs official updates\r\n"
    "  rootfs   - system (UBI/UBIFS; was mounted while it was read)\r\n"
    "  data     - settings, media library, logs (UBI/UBIFS; was mounted while it was read)\r\n"
    "data-files.tar.gz (if present) is a file-level copy of /data.\r\n"
    "font\\ holds the player's fonts as plain files: msyh.ttf (the factory font),\r\n"
    "m3pfix_font.ttf (a custom font, if one was installed) and MiniGUI.cfg (names the one in use).\r\n"
    "device-info.txt records the partition table, kernel and firmware state.\r\n"
    "MD5SUMS lists the checksum of every file.\r\n"
    "\r\n"
    "Keep this archive private: it contains FiiO's firmware and your own data.\r\n"
    "\r\n"
    "Restoring: the safe way to repair the system is the official firmware update (M3Pro.zip in the\r\n"
    "root of the SD card; hold Volume Up + Power while the player is off). The raw images are for\r\n"
    "inspection and for expert recovery; do not write them back without knowing UBI and NAND.\r\n";

static bool backup_run(LogFn log)
{
    char err[512], cmd[512];
    static char out[65536];
    int rc;
    if (!dev_init(err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    if (!dev_shell("id", out, sizeof out, &rc, err, sizeof err) || !strstr(out, "uid=0")) {
        logf_(log, "ERROR: no root shell. Enable ADB on the player and connect the cable.");
        return false;
    }
    if (!dev_shell("cat /proc/mtd", out, sizeof out, &rc, err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    Part parts[MAX_PARTS];
    int np = parse_mtd(out, parts);
    if (np == 0) { logf_(log, "ERROR: no partitions in /proc/mtd: %.200s", out); return false; }
    AcquireSRWLockExclusive(&g_lock);
    g_prog.parts = np;
    for (int i = 0; i < np; i++) g_prog.total += parts[i].size;
    ReleaseSRWLockExclusive(&g_lock);
    if (!dev_shell("df /tmp | tail -1", out, sizeof out, &rc, err, sizeof err)) { logf_(log, "ERROR: %s", err); return false; }
    unsigned avail = 0, dummy;
    char fs[64];
    sscanf(out, "%63s %u %u %u", fs, &dummy, &dummy, &avail);
    if (avail < (CHUNK_EB * 128u) + 1024) { logf_(log, "ERROR: not enough free RAM disk space (%u KiB).", avail); return false; }

    char dir[MAX_PATH], path[MAX_PATH + 64], tmp[MAX_PATH + 80];
    pp_data_dir(dir, sizeof dir, "backups");
    time_t now = time(NULL);
    struct tm *t = localtime(&now);
    snprintf(path, sizeof path, "%s\\m3pro-full-backup-%04d%02d%02d-%02d%02d%02d.zip", dir, t->tm_year + 1900,
             t->tm_mon + 1, t->tm_mday, t->tm_hour, t->tm_min, t->tm_sec);
    snprintf(tmp, sizeof tmp, "%s.part", path);
    ZipW *z = zipw_open(tmp);
    if (!z) { logf_(log, "ERROR: cannot create %s", tmp); return false; }

    static char sums[4096];
    sums[0] = 0;
    bool ok = true, all_complete = true;
    zipw_add(z, "README.txt", README, strlen(README));

    /* device information */
    if (dev_shell("echo '== /proc/mtd'; cat /proc/mtd; echo '== /proc/version'; cat /proc/version; "
                  "echo '== /proc/cmdline'; cat /proc/cmdline; echo '== mounts'; cat /proc/mounts; "
                  "echo '== df'; df; echo '== player'; ls -l /usr/project/bin/player; md5sum /usr/project/bin/player; "
                  "echo '== mtd ecc stats'; for d in /sys/class/mtd/mtd?; do echo $d $(cat $d/ecc_failures $d/corrected_bits "
                  "$d/bad_blocks 2>/dev/null); done; echo '== date'; date",
                  out, sizeof out, &rc, err, sizeof err))
        zipw_add(z, "device-info.txt", out, strlen(out));

    for (int i = 0; i < np && ok; i++) {
        Part *p = &parts[i];
        logf_(log, "Reading mtd%d \"%s\" (%u KiB)...", p->index, p->name, p->size / 1024);
        char stage[64];
        snprintf(stage, sizeof stage, "Reading the %s partition", p->name);
        prog_stage(stage, i + 1, p->name);
        bool complete;
        unsigned char *img = read_part(p, log, &complete);
        if (!img) { ok = false; break; }
        if (!complete) all_complete = false;
        char name[96], h[33], line[160];
        snprintf(name, sizeof name, "mtd%d-%s.bin", p->index, p->name);
        md5_hex(img, p->size, h);
        if (p->index <= 2) {
            /* partitions that are never written while running: cross-check the whole image */
            snprintf(cmd, sizeof cmd, "md5sum /dev/mtd%dro | cut -d' ' -f1", p->index);
            if (dev_shell(cmd, out, sizeof out, &rc, err, sizeof err) && strncmp(out, h, 32) != 0) {
                logf_(log, "ERROR: mtd%d whole-image checksum differs from the device (%.32s vs %s).", p->index, out, h);
                ok = false;
            }
        }
        snprintf(line, sizeof line, "%s  %s%s\n", h, name, complete ? "" : "  (READ ERRORS)");
        strncat(sums, line, sizeof sums - strlen(sums) - 1);
        log("  compressing...");
        prog_stage("Compressing into the zip", 0, NULL);
        if (!zipw_add(z, name, img, p->size)) { logf_(log, "ERROR: writing %s to the archive failed", name); ok = false; }
        free(img);
    }

    if (ok) {
        log("Copying /data as files...");
        prog_stage("Copying /data as files", 0, NULL);
        /* measure first (streamed, nothing stored), so the RAM disk can never fill up under the player */
        unsigned need = 0, free_kb = 0;
        if (dev_shell("tar czf - -C / data 2>/dev/null | wc -c", out, sizeof out, &rc, err, sizeof err)) need = (unsigned)strtoul(out, NULL, 10);
        if (dev_shell("df /tmp | tail -1", out, sizeof out, &rc, err, sizeof err)) sscanf(out, "%63s %u %u %u", fs, &dummy, &dummy, &free_kb);
        bool fits = need > 0 && need / 1024 + 2048 < free_kb;
        if (fits && dev_shell("tar czf /tmp/m3pfix_data.tgz -C / data 2>/dev/null", out, sizeof out, &rc, err, sizeof err) && rc == 0) {
            unsigned char *tgz = NULL;
            size_t len = 0;
            if (dev_pull("/tmp/m3pfix_data.tgz", &tgz, &len, err, sizeof err)) {
                char h[33], line[160];
                md5_hex(tgz, len, h);
                snprintf(line, sizeof line, "%s  data-files.tar.gz\n", h);
                strncat(sums, line, sizeof sums - strlen(sums) - 1);
                zipw_add(z, "data-files.tar.gz", tgz, len);
                free(tgz);
            }
        } else {
            logf_(log, "  skipped (%u KiB would not fit safely in the RAM disk); the raw data image is complete anyway.",
                  need / 1024);
        }
        dev_shell("rm -f /tmp/m3pfix_data.tgz", out, sizeof out, &rc, err, sizeof err);

        /* the player's fonts as plain files (they are inside the rootfs/data images too, but hard to get out):
         * the factory font, the custom one if any, and the configuration that names the one in use */
        log("Copying the player's fonts...");
        prog_stage("Copying the player's fonts", 0, NULL);
        static const char *const FONTS[][2] = {
            {"/usr/share/minigui/res/font/msyh.ttf", "font/msyh.ttf"},
            {"/data/m3pfix_font.ttf", "font/m3pfix_font.ttf"},
            {"/etc/MiniGUI.cfg", "font/MiniGUI.cfg"},
        };
        for (int i = 0; i < 3; i++) {
            snprintf(cmd, sizeof cmd, "[ -f %s ] && md5sum %s | cut -d' ' -f1", FONTS[i][0], FONTS[i][0]);
            if (!dev_shell(cmd, out, sizeof out, &rc, err, sizeof err) || rc != 0) continue; /* not there */
            char want[33] = "", h[33], line[160];
            sscanf(out, "%32s", want);
            unsigned char *f = NULL;
            size_t len = 0;
            if (!dev_pull(FONTS[i][0], &f, &len, err, sizeof err)) {
                logf_(log, "  WARNING: %s not copied: %s", FONTS[i][0], err);
                continue;
            }
            md5_hex(f, len, h);
            if (strcmp(h, want) != 0) {
                logf_(log, "  WARNING: %s did not transfer intact; left out (the partition images hold it).", FONTS[i][0]);
            } else {
                snprintf(line, sizeof line, "%s  %s\n", h, FONTS[i][1]);
                strncat(sums, line, sizeof sums - strlen(sums) - 1);
                if (!zipw_add(z, FONTS[i][1], f, len)) { logf_(log, "ERROR: writing %s to the archive failed", FONTS[i][1]); ok = false; }
                else logf_(log, "  %s (%.1f MB)", FONTS[i][1], len / 1048576.0);
            }
            free(f);
        }
        zipw_add(z, "MD5SUMS", sums, strlen(sums));
    }

    if (!zipw_close(z)) ok = false;
    if (!ok) {
        DeleteFileA(tmp);
        log("ERROR: backup failed; the incomplete archive was deleted. The player was not changed.");
        return false;
    }
    if (!MoveFileExA(tmp, path, MOVEFILE_REPLACE_EXISTING)) { logf_(log, "ERROR: cannot rename %s", tmp); return false; }
    logf_(log, "Backup complete%s: %s", all_complete ? "" : " WITH READ ERRORS (see MD5SUMS)", path);
    return true;
}

bool backup_exists(char *name, int size)
{
    char dir[600], pattern[700];
    pp_data_dir(dir, sizeof dir, "backups");
    snprintf(pattern, sizeof pattern, "%s\\m3pro-full-backup-*.zip", dir);
    WIN32_FIND_DATAA fd;
    HANDLE h = FindFirstFileA(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return false;
    char newest[MAX_PATH] = "";
    do {
        if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && fd.nFileSizeLow + fd.nFileSizeHigh > 0 &&
            strcmp(fd.cFileName, newest) > 0)                         /* the names sort by date */
            snprintf(newest, sizeof newest, "%s", fd.cFileName);
    } while (FindNextFileA(h, &fd));
    FindClose(h);
    if (name && size > 0) snprintf(name, size, "%s", newest);
    return newest[0] != 0;
}

bool backup_full(LogFn log)
{
    AcquireSRWLockExclusive(&g_lock);
    g_prog = (BackupProgress){.running = true};
    snprintf(g_prog.stage, sizeof g_prog.stage, "Connecting to the player");
    ReleaseSRWLockExclusive(&g_lock);
    bool ok = backup_run(log);
    AcquireSRWLockExclusive(&g_lock);
    g_prog.running = false;
    g_prog.finished = true;
    g_prog.ok = ok;
    ReleaseSRWLockExclusive(&g_lock);
    return ok;
}
