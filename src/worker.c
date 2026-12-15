#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "backup.h"
#include "device.h"
#include "firmware.h"
#include "font.h"
#include "language.h"
#include "worker.h"

#define LOG_MAX 400
#define LOG_LEN 300

static CRITICAL_SECTION g_cs;
static char g_log[LOG_MAX][LOG_LEN];
static int g_log_n;
static volatile LONG g_busy;
static JobKind g_job;
static PatchWanted g_want;
static int g_lang;
static PlayerState g_state;
static bool g_state_new;
static volatile LONG g_present;

static DWORD WINAPI poll(LPVOID arg)
{
    (void)arg;
    for (;;) {
        if (!g_busy) InterlockedExchange(&g_present, dev_present() ? 1 : 0);
        Sleep(2000);
    }
    return 0;
}

bool worker_present(void) { return g_present != 0; }

void worker_init(void)
{
    InitializeCriticalSection(&g_cs);
    HANDLE h = CreateThread(NULL, 0, poll, NULL, 0, NULL);
    if (h) CloseHandle(h);
}

void worker_log(const char *line)
{
    EnterCriticalSection(&g_cs);
    if (g_log_n == LOG_MAX) {
        memmove(g_log[0], g_log[1], (LOG_MAX - 1) * LOG_LEN);
        g_log_n--;
    }
    snprintf(g_log[g_log_n++], LOG_LEN, "%s", line);
    LeaveCriticalSection(&g_cs);
}

int worker_log_count(void)
{
    EnterCriticalSection(&g_cs);
    int n = g_log_n;
    LeaveCriticalSection(&g_cs);
    return n;
}

void worker_log_line(int index, char *out, int size)
{
    EnterCriticalSection(&g_cs);
    snprintf(out, size, "%s", (index >= 0 && index < g_log_n) ? g_log[index] : "");
    LeaveCriticalSection(&g_cs);
}

static DWORD WINAPI run(LPVOID arg)
{
    (void)arg;
    PlayerState st;
    EnterCriticalSection(&g_cs);
    st = g_state;
    LeaveCriticalSection(&g_cs);
    switch (g_job) {
    case JOB_CONNECT:
        if (pp_connect(&st, worker_log)) {
            char err[300];
            st.language_known = lang_read(&st.language, err, sizeof err);
            const Language *l = st.language_known ? lang_by_value(st.language) : NULL;
            if (l) {
                char line[120];
                snprintf(line, sizeof line, "Menu language: %s.", l->name);
                worker_log(line);
            } else {
                char line[400];
                snprintf(line, sizeof line, "WARNING: menu language not read: %s", st.language_known ? "unknown value" : err);
                worker_log(line);
                st.language_known = false;
            }
        }
        break;
    case JOB_LANGUAGE:
        lang_set(g_lang, worker_log);
        st.connected = false; /* the player restarts in every case */
        st.firmware_ok = false;
        break;
    case JOB_APPLY: pp_apply(&st, &g_want, worker_log); break;
    case JOB_APPLY_REBOOT:
        if (pp_apply(&st, &g_want, worker_log)) {
            pp_reboot(worker_log);
            st.connected = false;
            st.firmware_ok = false;
        }
        break;
    case JOB_BACKUP: backup_full(worker_log); break;
    case JOB_ADB_ON: pp_set_permanent_adb(&st, true, worker_log); break;
    case JOB_ADB_OFF: pp_set_permanent_adb(&st, false, worker_log); break;
    case JOB_SET_CLOCK: pp_set_clock(&st, worker_log); break;
    case JOB_COPY_FW: fw_copy_to_player(worker_log); break;
    case JOB_FONT_INSTALL:
    case JOB_FONT_FACTORY:
        /* both reboot the player on success */
        if (g_job == JOB_FONT_INSTALL ? font_install(&st, worker_log) : font_factory(&st, worker_log)) {
            st.connected = false;
            st.firmware_ok = false;
        }
        break;
    case JOB_REBOOT:
        pp_reboot(worker_log);
        st.connected = false;
        st.firmware_ok = false;
        break;
    }
    EnterCriticalSection(&g_cs);
    g_state = st;
    g_state_new = true;
    LeaveCriticalSection(&g_cs);
    InterlockedExchange(&g_busy, 0);
    return 0;
}

bool worker_busy(void) { return g_busy != 0; }

JobKind worker_job(void) { return g_job; }

bool worker_start(JobKind kind, const PatchWanted *want)
{
    if (kind != JOB_CONNECT && kind != JOB_BACKUP && !backup_exists(NULL, 0)) {
        worker_log("ERROR: make a full backup first ('Full backup (zip)'): m3pfix changes nothing on the player "
                   "until one exists.");
        return false;
    }
    if (InterlockedCompareExchange(&g_busy, 1, 0) != 0) return false;
    g_job = kind;
    if (want) g_want = *want;
    HANDLE h = CreateThread(NULL, 0, run, NULL, 0, NULL);
    if (!h) {
        InterlockedExchange(&g_busy, 0);
        return false;
    }
    CloseHandle(h);
    return true;
}

bool worker_start_language(int value)
{
    if (worker_busy()) return false;
    g_lang = value;
    return worker_start(JOB_LANGUAGE, NULL);
}

bool worker_take_state(PlayerState *out)
{
    EnterCriticalSection(&g_cs);
    bool n = g_state_new;
    if (n) {
        *out = g_state;
        g_state_new = false;
    }
    LeaveCriticalSection(&g_cs);
    return n;
}
