#ifndef M3PFIX_DEVICE_H
#define M3PFIX_DEVICE_H

#include <stdbool.h>
#include <stddef.h>

/* Transport-neutral access to the player over ADB.
 * The built-in ADB-over-WinUSB client (device_winusb.c) is used first; adb.exe (device_adbexe.c)
 * is only a fallback. See device.c. Every function writes a human-readable reason into err on failure. */

bool dev_init(char *err, int err_size);

/* Cheap check, safe to call every few seconds: is a device attached and answering? */
bool dev_present(void);

/* Which transport is in use: "built-in USB", "adb.exe" or "none". */
const char *dev_backend_name(void);

/* Run a shell command on the device. out receives stdout+stderr. *rc receives the command's exit code. */
bool dev_shell(const char *cmd, char *out, int out_size, int *rc, char *err, int err_size);

/* Copy a whole remote file into a malloc'd buffer (caller frees). */
bool dev_pull(const char *remote, unsigned char **data, size_t *len, char *err, int err_size);

/* Write a buffer to a remote file (created or replaced). */
bool dev_push(const unsigned char *data, size_t len, const char *remote, char *err, int err_size);

#endif
