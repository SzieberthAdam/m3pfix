#ifndef M3PFIX_WORKER_H
#define M3PFIX_WORKER_H

#include <stdbool.h>
#include "player_patch.h"

/* Runs device jobs on a background thread so the window stays responsive. */
typedef enum { JOB_CONNECT, JOB_APPLY, JOB_APPLY_REBOOT, JOB_REBOOT, JOB_BACKUP, JOB_ADB_ON, JOB_ADB_OFF, JOB_SET_CLOCK, JOB_COPY_FW, JOB_FONT_INSTALL, JOB_FONT_FACTORY, JOB_LANGUAGE, JOB_LANG_SLOTS } JobKind;

void worker_init(void);
/* The log only, with no USB polling (the screenshot mode of main.c). */
void worker_init_offline(void);
bool worker_busy(void);
/* The running job (or the last one, when idle). */
JobKind worker_job(void);
/* Result of the background presence poll (every 2 s while no job runs). */
bool worker_present(void);
/* Start a job; want is copied (used by JOB_APPLY and JOB_APPLY_REBOOT, NULL otherwise). Returns false if a job is
 * running, or (with a log line) if the job would change the device while no full backup exists: only JOB_CONNECT
 * and JOB_BACKUP run without one. JOB_APPLY_REBOOT restarts the player after a successful write. */
bool worker_start(JobKind kind, const PatchWanted *want);
/* JOB_LANGUAGE: store the player's menu language (a value of language.h) and restart the player. */
bool worker_start_language(int value);
/* JOB_LANG_SLOTS: write the player's language list (NULL: unchanged) and the language it starts in (-1: unchanged)
 * (language.h, slots_set), and restart the player. */
bool worker_start_slots(const char slots[11][8], int value);

/* Snapshot of the player state after the last finished job. Returns true once per change. */
bool worker_take_state(PlayerState *out);

/* Log lines (oldest first). */
int worker_log_count(void);
void worker_log_line(int index, char *out, int size);
void worker_log(const char *line);

#endif
