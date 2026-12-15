/* Built-in ADB client over WinUSB: no adb.exe needed.
 *
 * Windows binds its inbox WinUSB driver to the player's ADB interface (class FF/42/01) and publishes
 * it under the standard Android ADB interface GUID, so we can open it with SetupAPI + WinUSB and
 * speak the ADB protocol (CNXN/OPEN/OKAY/WRTE/CLSE messages) and the sync protocol ourselves.
 * Protocol reference: AOSP system/core/adb/protocol.txt and SYNC.TXT. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <setupapi.h>
#include <winusb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "device_backends.h"

static const GUID ADB_GUID = {0xF72FE0D4, 0xCBCB, 0x407d, {0x88, 0x14, 0x9E, 0xD6, 0x73, 0xD0, 0xDD, 0x6B}};

#define A_CNXN 0x4e584e43u
#define A_OPEN 0x4e45504fu
#define A_OKAY 0x59414b4fu
#define A_CLSE 0x45534c43u
#define A_WRTE 0x45545257u
#define A_AUTH 0x48545541u
#define A_VERSION 0x01000000u
#define HOST_MAXDATA 4096u
#define IO_TIMEOUT_MS 2000
#define OP_TIMEOUT_MS 180000 /* a single message may take this long (dd of a 4 MiB chunk + md5) */

typedef struct {
    HANDLE file;
    WINUSB_INTERFACE_HANDLE wu;
    UCHAR in, out;
    unsigned maxdata;
    unsigned next_id;
    bool open;
} Conn;
static Conn g;

typedef struct {
    unsigned cmd, a0, a1, len;
    unsigned char data[1 << 18]; /* device maxdata is at most 256 KiB */
} Msg;
static Msg g_msg;

typedef struct {
    unsigned local, remote;
    bool closed, okay;
    unsigned char *rx;
    size_t rx_len, rx_cap;
} Stream;

static void set_err(char *err, int size, const char *what)
{
    snprintf(err, size, "%s (Windows error %lu)", what, (unsigned long)GetLastError());
}

static bool find_path(char *path, int size)
{
    HDEVINFO set = SetupDiGetClassDevsA(&ADB_GUID, NULL, NULL, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE);
    if (set == INVALID_HANDLE_VALUE) return false;
    bool found = false;
    SP_DEVICE_INTERFACE_DATA ifd;
    memset(&ifd, 0, sizeof ifd);
    ifd.cbSize = sizeof ifd;
    for (DWORD i = 0; !found && SetupDiEnumDeviceInterfaces(set, NULL, &ADB_GUID, i, &ifd); i++) {
        DWORD need = 0;
        SetupDiGetDeviceInterfaceDetailA(set, &ifd, NULL, 0, &need, NULL);
        SP_DEVICE_INTERFACE_DETAIL_DATA_A *det = malloc(need);
        if (!det) break;
        det->cbSize = sizeof *det;
        if (SetupDiGetDeviceInterfaceDetailA(set, &ifd, det, need, NULL, NULL)) {
            /* only the FiiO player (Google VID 18d1, PID d002 as set by the firmware) */
            char low[1024];
            snprintf(low, sizeof low, "%s", det->DevicePath);
            CharLowerA(low);
            if (strstr(low, "vid_18d1&pid_d002")) {
                snprintf(path, size, "%s", det->DevicePath);
                found = true;
            }
        }
        free(det);
    }
    SetupDiDestroyDeviceInfoList(set);
    return found;
}

bool wu_present(void)
{
    char path[1024];
    return find_path(path, sizeof path);
}

static void conn_close(void)
{
    if (g.wu) WinUsb_Free(g.wu);
    if (g.file && g.file != INVALID_HANDLE_VALUE) CloseHandle(g.file);
    memset(&g, 0, sizeof g);
}

static bool usb_write(const void *buf, unsigned len)
{
    const unsigned char *p = buf;
    while (len) {
        ULONG done = 0;
        if (!WinUsb_WritePipe(g.wu, g.out, (PUCHAR)p, len, &done, NULL) || done == 0) return false;
        p += done;
        len -= done;
    }
    return true;
}

/* read exactly len bytes; tolerates timeouts while the device is busy, up to OP_TIMEOUT_MS */
static bool usb_read(void *buf, unsigned len)
{
    unsigned char *p = buf;
    DWORD start = GetTickCount();
    while (len) {
        ULONG done = 0;
        BOOL ok = WinUsb_ReadPipe(g.wu, g.in, p, len, &done, NULL);
        if (!ok && GetLastError() != ERROR_SEM_TIMEOUT) return false;
        p += done;
        len -= done;
        if (!ok && GetTickCount() - start > OP_TIMEOUT_MS) return false;
    }
    return true;
}

static bool send_msg(unsigned cmd, unsigned a0, unsigned a1, const void *data, unsigned len)
{
    unsigned sum = 0;
    for (unsigned i = 0; i < len; i++) sum += ((const unsigned char *)data)[i];
    unsigned h[6] = {cmd, a0, a1, len, sum, cmd ^ 0xffffffffu};
    if (!usb_write(h, sizeof h)) return false;
    return len == 0 || usb_write(data, len);
}

static bool recv_msg(void)
{
    unsigned h[6];
    if (!usb_read(h, sizeof h)) return false;
    if (h[5] != (h[0] ^ 0xffffffffu) || h[3] > sizeof g_msg.data) return false;
    g_msg.cmd = h[0];
    g_msg.a0 = h[1];
    g_msg.a1 = h[2];
    g_msg.len = h[3];
    return g_msg.len == 0 || usb_read(g_msg.data, g_msg.len);
}

static bool conn_open(char *err, int err_size)
{
    if (g.open) return true;
    char path[1024];
    if (!find_path(path, sizeof path)) {
        snprintf(err, err_size, "no player with ADB found on USB");
        return false;
    }
    g.file = CreateFileA(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING,
                         FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OVERLAPPED, NULL);
    if (g.file == INVALID_HANDLE_VALUE) {
        set_err(err, err_size, "cannot open the player's USB interface (is another ADB program using it? run 'adb kill-server')");
        conn_close();
        return false;
    }
    if (!WinUsb_Initialize(g.file, &g.wu)) {
        set_err(err, err_size, "WinUSB initialisation failed");
        conn_close();
        return false;
    }
    USB_INTERFACE_DESCRIPTOR ifd;
    if (!WinUsb_QueryInterfaceSettings(g.wu, 0, &ifd)) {
        set_err(err, err_size, "cannot read the USB interface");
        conn_close();
        return false;
    }
    for (UCHAR i = 0; i < ifd.bNumEndpoints; i++) {
        WINUSB_PIPE_INFORMATION pi;
        if (WinUsb_QueryPipe(g.wu, 0, i, &pi) && pi.PipeType == UsbdPipeTypeBulk) {
            if (USB_ENDPOINT_DIRECTION_IN(pi.PipeId)) g.in = pi.PipeId;
            else g.out = pi.PipeId;
        }
    }
    if (!g.in || !g.out) {
        snprintf(err, err_size, "the USB interface has no bulk endpoints");
        conn_close();
        return false;
    }
    ULONG to = IO_TIMEOUT_MS;
    WinUsb_SetPipePolicy(g.wu, g.in, PIPE_TRANSFER_TIMEOUT, sizeof to, &to);
    WinUsb_SetPipePolicy(g.wu, g.out, PIPE_TRANSFER_TIMEOUT, sizeof to, &to);
    WinUsb_FlushPipe(g.wu, g.in);

    static const char banner[] = "host::m3pfix";
    if (!send_msg(A_CNXN, A_VERSION, HOST_MAXDATA, banner, sizeof banner)) {
        set_err(err, err_size, "USB write failed");
        conn_close();
        return false;
    }
    for (int tries = 0; tries < 8; tries++) {
        if (!recv_msg()) break;
        if (g_msg.cmd == A_CNXN) {
            g.maxdata = g_msg.a1 < HOST_MAXDATA ? g_msg.a1 : HOST_MAXDATA;
            if (g.maxdata < 64) g.maxdata = HOST_MAXDATA;
            g.open = true;
            return true;
        }
        if (g_msg.cmd == A_AUTH) {
            snprintf(err, err_size, "the player asks for ADB authorisation, which m3pfix does not support");
            conn_close();
            return false;
        }
        /* anything else is a leftover from an earlier session: ignore it */
    }
    snprintf(err, err_size, "the player did not answer the ADB handshake");
    conn_close();
    return false;
}

static bool rx_append(Stream *s, const unsigned char *p, size_t n)
{
    if (s->rx_len + n > s->rx_cap) {
        size_t cap = s->rx_cap ? s->rx_cap * 2 : 65536;
        while (cap < s->rx_len + n) cap *= 2;
        unsigned char *b = realloc(s->rx, cap);
        if (!b) return false;
        s->rx = b;
        s->rx_cap = cap;
    }
    memcpy(s->rx + s->rx_len, p, n);
    s->rx_len += n;
    return true;
}

/* handle one incoming message for stream s */
static bool pump(Stream *s)
{
    if (!recv_msg()) return false;
    if (g_msg.a1 != s->local) return true; /* not ours (stale): ignore */
    switch (g_msg.cmd) {
    case A_OKAY:
        s->remote = g_msg.a0;
        s->okay = true;
        return true;
    case A_WRTE:
        if (!rx_append(s, g_msg.data, g_msg.len)) return false;
        return send_msg(A_OKAY, s->local, s->remote, NULL, 0);
    case A_CLSE:
        s->closed = true;
        return true;
    default:
        return true;
    }
}

static bool st_open_once(Stream *s, const char *service, char *err, int err_size);

/* Open a stream; if that fails before anything was sent (e.g. the player restarted and the old
 * USB handle is stale), reconnect once. Commands are never sent twice. */
static bool st_open(Stream *s, const char *service, char *err, int err_size)
{
    if (st_open_once(s, service, err, err_size)) return true;
    conn_close();
    return st_open_once(s, service, err, err_size);
}

static bool st_open_once(Stream *s, const char *service, char *err, int err_size)
{
    memset(s, 0, sizeof *s);
    if (!conn_open(err, err_size)) return false;
    s->local = ++g.next_id;
    if (!send_msg(A_OPEN, s->local, 0, service, (unsigned)strlen(service) + 1)) goto io;
    while (!s->okay && !s->closed)
        if (!pump(s)) goto io;
    if (s->closed) {
        snprintf(err, err_size, "the player refused the ADB service");
        return false;
    }
    return true;
io:
    set_err(err, err_size, "USB transfer failed");
    conn_close();
    return false;
}

static bool st_write(Stream *s, const void *data, size_t len)
{
    const unsigned char *p = data;
    while (len) {
        unsigned n = len > g.maxdata ? g.maxdata : (unsigned)len;
        s->okay = false;
        if (!send_msg(A_WRTE, s->local, s->remote, p, n)) return false;
        while (!s->okay) {
            if (s->closed) return false;
            if (!pump(s)) return false;
        }
        p += n;
        len -= n;
    }
    return true;
}

/* wait until at least n bytes are buffered */
static bool st_need(Stream *s, size_t n)
{
    while (s->rx_len < n) {
        if (s->closed) return false;
        if (!pump(s)) return false;
    }
    return true;
}

static void st_consume(Stream *s, size_t n)
{
    memmove(s->rx, s->rx + n, s->rx_len - n);
    s->rx_len -= n;
}

static void st_close(Stream *s)
{
    /* late messages for this stream are ignored by pump() (their local id no longer matches) */
    if (!s->closed && g.open) send_msg(A_CLSE, s->local, s->remote, NULL, 0);
    free(s->rx);
    memset(s, 0, sizeof *s);
}

bool wu_init(char *err, int err_size) { return conn_open(err, err_size); }

bool wu_shell(const char *cmd, char *out, int out_size, int *rc, char *err, int err_size)
{
    static char service[8192];
    snprintf(service, sizeof service, "shell:%s; echo __M3PFIX_RC=$?", cmd);
    Stream s;
    if (!st_open(&s, service, err, err_size)) return false;
    while (!s.closed)
        if (!pump(&s)) {
            set_err(err, err_size, "USB transfer failed during shell command");
            free(s.rx);
            conn_close();
            return false;
        }
    rx_append(&s, (const unsigned char *)"", 1);
    char *text = (char *)s.rx, *w = text;
    for (char *r = text; *r; r++)
        if (*r != '\r') *w++ = *r;
    *w = 0;
    char *m = strstr(text, "__M3PFIX_RC=");
    bool ok = m != NULL;
    if (ok) {
        *rc = atoi(m + 9);
        *m = 0;
        snprintf(out, out_size, "%s", text);
    } else {
        snprintf(err, err_size, "no exit status from device: %.300s", text);
    }
    free(s.rx);
    return ok;
}

static void le32(unsigned char *p, unsigned v)
{
    p[0] = v & 0xff; p[1] = (v >> 8) & 0xff; p[2] = (v >> 16) & 0xff; p[3] = v >> 24;
}
static unsigned rd32(const unsigned char *p) { return p[0] | p[1] << 8 | p[2] << 16 | (unsigned)p[3] << 24; }

bool wu_pull(const char *remote, unsigned char **data, size_t *len, char *err, int err_size)
{
    err[0] = 0;
    Stream s;
    if (!st_open(&s, "sync:", err, err_size)) return false;
    size_t pl = strlen(remote);
    unsigned char req[8 + 1024];
    if (pl > 1024) pl = 1024;
    memcpy(req, "RECV", 4);
    le32(req + 4, (unsigned)pl);
    memcpy(req + 8, remote, pl);
    unsigned char *buf = NULL;
    size_t used = 0, cap = 0;
    bool ok = st_write(&s, req, 8 + pl);
    while (ok) {
        if (!st_need(&s, 8)) { ok = false; break; }
        unsigned n = rd32(s.rx + 4);
        if (memcmp(s.rx, "DONE", 4) == 0) { st_consume(&s, 8); break; }
        if (memcmp(s.rx, "FAIL", 4) == 0) {
            ok = st_need(&s, 8 + n);
            snprintf(err, err_size, "pull %s refused: %.*s", remote, ok ? (int)n : 0, (char *)s.rx + 8);
            ok = false;
            break;
        }
        if (memcmp(s.rx, "DATA", 4) != 0 || !st_need(&s, 8 + (size_t)n)) { ok = false; break; }
        if (used + n > cap) {
            cap = cap ? cap * 2 : 1 << 20;
            while (cap < used + n) cap *= 2;
            unsigned char *b = realloc(buf, cap);
            if (!b) { ok = false; break; }
            buf = b;
        }
        memcpy(buf + used, s.rx + 8, n);
        used += n;
        st_consume(&s, 8 + (size_t)n);
    }
    if (ok) {
        unsigned char quit[8] = {'Q', 'U', 'I', 'T', 0, 0, 0, 0};
        st_write(&s, quit, 8);
    } else if (!err[0] || !strstr(err, "refused")) {
        set_err(err, err_size, "USB transfer failed during file read");
    }
    st_close(&s);
    if (!ok) {
        free(buf);
        if (!strstr(err, "refused")) conn_close();
        return false;
    }
    *data = buf ? buf : malloc(1);
    *len = used;
    return true;
}

bool wu_push(const unsigned char *data, size_t len, const char *remote, char *err, int err_size)
{
    Stream s;
    if (!st_open(&s, "sync:", err, err_size)) return false;
    char spec[1100];
    int sl = snprintf(spec, sizeof spec, "%s,%u", remote, 0100644u);
    unsigned char hdr[8 + sizeof spec];
    memcpy(hdr, "SEND", 4);
    le32(hdr + 4, (unsigned)sl);
    memcpy(hdr + 8, spec, sl);
    bool ok = st_write(&s, hdr, 8 + sl);
    size_t chunk = g.maxdata - 8;
    unsigned char *pkt = malloc(g.maxdata);
    for (size_t off = 0; ok && off < len; off += chunk) {
        size_t n = len - off < chunk ? len - off : chunk;
        memcpy(pkt, "DATA", 4);
        le32(pkt + 4, (unsigned)n);
        memcpy(pkt + 8, data + off, n);
        ok = st_write(&s, pkt, 8 + n);
    }
    free(pkt);
    if (ok) {
        unsigned char done[8] = {'D', 'O', 'N', 'E'};
        le32(done + 4, (unsigned)time(NULL));
        ok = st_write(&s, done, 8) && st_need(&s, 8);
    }
    if (ok && memcmp(s.rx, "OKAY", 4) != 0) {
        unsigned n = rd32(s.rx + 4);
        bool have = st_need(&s, 8 + n);
        snprintf(err, err_size, "push %s refused: %.*s", remote, have ? (int)n : 0, (char *)s.rx + 8);
        st_close(&s);
        return false;
    }
    if (ok) {
        unsigned char quit[8] = {'Q', 'U', 'I', 'T', 0, 0, 0, 0};
        st_write(&s, quit, 8);
    } else {
        set_err(err, err_size, "USB transfer failed during file write");
    }
    st_close(&s);
    if (!ok) conn_close();
    return ok;
}

void wu_reset(void) { conn_close(); }
