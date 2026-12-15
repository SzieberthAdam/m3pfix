#ifndef M3PFIX_ADB_H
#define M3PFIX_ADB_H

#include <stdbool.h>

/* Find adb.exe: next to m3pfix.exe, then on PATH. Returns false if not found. */
bool adb_locate(char *path, int size);

/* Run `adb <args>` without a console window; capture stdout+stderr (truncated to out_size).
 * Returns the process exit code, or -1 if it could not be started. */
int adb_run(const char *adb, const char *args, char *out, int out_size);

#endif
