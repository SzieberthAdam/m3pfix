#ifndef M3PFIX_DEVICE_BACKENDS_H
#define M3PFIX_DEVICE_BACKENDS_H

#include <stdbool.h>
#include <stddef.h>

/* Built-in ADB over WinUSB (device_winusb.c). */
bool wu_present(void);
bool wu_init(char *err, int err_size);
bool wu_shell(const char *cmd, char *out, int out_size, int *rc, char *err, int err_size);
bool wu_pull(const char *remote, unsigned char **data, size_t *len, char *err, int err_size);
bool wu_push(const unsigned char *data, size_t len, const char *remote, char *err, int err_size);
void wu_reset(void);

/* Fallback through adb.exe (device_adbexe.c). */
bool ax_present(void);
bool ax_init(char *err, int err_size);
bool ax_shell(const char *cmd, char *out, int out_size, int *rc, char *err, int err_size);
bool ax_pull(const char *remote, unsigned char **data, size_t *len, char *err, int err_size);
bool ax_push(const unsigned char *data, size_t len, const char *remote, char *err, int err_size);

#endif
