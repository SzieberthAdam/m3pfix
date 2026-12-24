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
static char g_slots[11][8];
static bool g_slots_changed;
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

void worker_init_offline(void)
{
    InitializeCriticalSection(&g_cs);
}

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
    /* also into m3pfix-data\logs\m3pfix-<date>.log, with the time, so that nothing is lost when the window closes */
    static char dir[600];
    if (!dir[0]) pp_data_dir(dir, sizeof dir, "logs");
    SYSTEMTIME t;
    GetLocalTime(&t);
    char path[700];
    snprintf(path, sizeof path, "%s\\m3pfix-%04d-%02d-%02d.log", dir, t.wYear, t.wMonth, t.wDay);
    FILE *f = fopen(path, "a");
    if (f) {
        fprintf(f, "%02d:%02d:%02d %s\n", t.wHour, t.wMinute, t.wSecond, line);
        fclose(f);
    }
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

/* F4: after the program write, Custom 1-3 and the presets' names (eq.h), with the player stopped: the program write
 * stops it when it writes anything, and this stops it when only these changed. */
static bool apply_eq_extras(PlayerState *st)
{
    bool customs = !eq_customs_equal(&g_want.eq, &st->eq);
    bool names = st->eq_names_known && !eq_names_equal(&g_want.eq, &st->eq);
    if (!customs && !names) return true;
    if (!lang_stop_player(worker_log)) return false;
    if (customs && !pp_write_customs(st, &g_want.eq, worker_log)) return false;
    if (names) {
        if (!lang_files_write_stopped((const char (*)[8])st->lang_slots, &g_want.eq, worker_log)) return false;
        for (int p = 0; p < EQ_PRESETS; p++) {
            memcpy(st->eq.preset[p].key, g_want.eq.preset[p].key, sizeof st->eq.preset[p].key);
            memcpy(st->eq.preset[p].name, g_want.eq.preset[p].name, sizeof st->eq.preset[p].name);
        }
    }
    return true;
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
            if (!st.language_known) { Sleep(1000); st.language_known = lang_read(&st.language, err, sizeof err); }
            st.lang_slots_known = slots_read(st.lang_slots, err, sizeof err);
            if (!st.lang_slots_known) { Sleep(1000); st.lang_slots_known = slots_read(st.lang_slots, err, sizeof err); }
            st.eq_names_known = st.lang_slots_known && eq_names_read(&st.eq, err, sizeof err);
            if (st.lang_slots_known && !st.eq_names_known) {
                char line[400];
                snprintf(line, sizeof line, "WARNING: the EQ names not read: %s", err);
                worker_log(line);
            }
            if (!st.lang_slots_known) {
                char line[400];
                snprintf(line, sizeof line, "WARNING: the player's language list not read: %s", err);
                worker_log(line);
                slots_factory(st.lang_slots);
            }
            const Language *l = st.language_known ? lang_by_value(st.language) : NULL;
            if (l) {
                char line[160];
                const SlotLanguage *in = slot_language(st.lang_slots[st.language]);
                if (in && strcmp(in->code, l->code))
                    snprintf(line, sizeof line, "Menu language: %s (in the slot of %s).", in->name, l->name);
                else snprintf(line, sizeof line, "Menu language: %s.", l->name);
                worker_log(line);
            } else {
                char line[400];
                snprintf(line, sizeof line, "WARNING: menu language not read: %s", st.language_known ? "unknown value" : err);
                worker_log(line);
                st.language_known = false;
            }
        }
        break;
    case JOB_LANG_SLOTS:
    {
        bool restarted;
        slots_set(g_slots_changed ? (const char (*)[8])g_slots : NULL, st.eq_names_known ? &st.eq : NULL, g_lang,
                  &restarted, worker_log);
        if (restarted) { /* the player restarts: read it again when it is back */
            st.connected = false;
            st.firmware_ok = false;
        }
    }
        break;
    case JOB_LANGUAGE:
        lang_set(g_lang, worker_log);
        st.connected = false; /* the player restarts in every case */
        st.firmware_ok = false;
        break;
    case JOB_APPLY:
    case JOB_APPLY_REBOOT:
        if (pp_apply(&st, &g_want, worker_log) && apply_eq_extras(&st) && g_job == JOB_APPLY_REBOOT) {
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

bool worker_start_slots(const char slots[11][8], int value)
{
    if (worker_busy()) return false;
    g_slots_changed = slots != NULL;
    if (slots) memcpy(g_slots, slots, sizeof g_slots);
    g_lang = value;
    return worker_start(JOB_LANG_SLOTS, NULL);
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
