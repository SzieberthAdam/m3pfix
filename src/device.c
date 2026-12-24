/* Chooses the transport: the built-in WinUSB client first, adb.exe only as a fallback
 * (for example when a running adb server already holds the USB interface). */
#include <string.h>
#include <stdio.h>
#include "device.h"
#include "device_backends.h"

typedef enum { BK_NONE, BK_WINUSB, BK_ADBEXE } Backend;
static Backend g_bk;

bool dev_init(char *err, int err_size)
{
    char e1[512] = "", e2[512] = "";
    if (wu_init(e1, sizeof e1)) { g_bk = BK_WINUSB; return true; }
    if (ax_init(e2, sizeof e2) && ax_present()) { g_bk = BK_ADBEXE; return true; }
    g_bk = BK_NONE;
    snprintf(err, err_size, "%s", e1);
    return false;
}

/* Only asks Windows whether the ADB interface is present: never starts adb.exe, because a running
 * adb server would grab the interface and lock out the built-in client. */
bool dev_present(void) { return wu_present(); }

const char *dev_backend_name(void)
{
    return g_bk == BK_WINUSB ? "built-in USB" : g_bk == BK_ADBEXE ? "adb.exe" : "none";
}

bool dev_shell(const char *cmd, char *out, int out_size, int *rc, char *err, int err_size)
{
    /* both backends append "; echo <exit status>": a command that ends in ";" would give ";;", a syntax error */
    static char trimmed[8192];
    size_t n = strlen(cmd);
    while (n && (cmd[n - 1] == ' ' || cmd[n - 1] == ';' || cmd[n - 1] == '\n')) n--;
    if (n >= sizeof trimmed) { snprintf(err, err_size, "shell command too long"); return false; }
    memcpy(trimmed, cmd, n);
    trimmed[n] = 0;
    if (g_bk == BK_ADBEXE) return ax_shell(trimmed, out, out_size, rc, err, err_size);
    return wu_shell(trimmed, out, out_size, rc, err, err_size);
}

bool dev_pull(const char *remote, unsigned char **data, size_t *len, char *err, int err_size)
{
    if (g_bk == BK_ADBEXE) return ax_pull(remote, data, len, err, err_size);
    return wu_pull(remote, data, len, err, err_size);
}

bool dev_push(const unsigned char *data, size_t len, const char *remote, char *err, int err_size)
{
    if (g_bk == BK_ADBEXE) return ax_push(data, len, remote, err, err_size);
    return wu_push(data, len, remote, err, err_size);
}
