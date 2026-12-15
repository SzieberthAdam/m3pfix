#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "adb.h"

bool adb_locate(char *path, int size)
{
    char dir[MAX_PATH];
    DWORD n = GetModuleFileNameA(NULL, dir, MAX_PATH);
    if (n > 0 && n < MAX_PATH) {
        char *slash = strrchr(dir, '\\');
        if (slash) {
            slash[1] = 0;
            snprintf(path, size, "%sadb.exe", dir);
            if (GetFileAttributesA(path) != INVALID_FILE_ATTRIBUTES) return true;
        }
    }
    char found[MAX_PATH];
    if (SearchPathA(NULL, "adb.exe", NULL, MAX_PATH, found, NULL) > 0) {
        snprintf(path, size, "%s", found);
        return true;
    }
    return false;
}

int adb_run(const char *adb, const char *args, char *out, int out_size)
{
    if (out_size > 0) out[0] = 0;
    SECURITY_ATTRIBUTES sa = {sizeof sa, NULL, TRUE};
    HANDLE rd, wr;
    if (!CreatePipe(&rd, &wr, &sa, 0)) return -1;
    SetHandleInformation(rd, HANDLE_FLAG_INHERIT, 0);

    STARTUPINFOA si = {0};
    si.cb = sizeof si;
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdOutput = wr;
    si.hStdError = wr;
    HANDLE nul = CreateFileA("NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa, OPEN_EXISTING, 0, NULL);
    si.hStdInput = nul;
    PROCESS_INFORMATION pi;

    static char cmd[8192];
    snprintf(cmd, sizeof cmd, "\"%s\" %s", adb, args);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, TRUE, CREATE_NO_WINDOW, NULL, NULL, &si, &pi)) {
        CloseHandle(rd);
        CloseHandle(wr);
        if (nul != INVALID_HANDLE_VALUE) CloseHandle(nul);
        return -1;
    }
    CloseHandle(wr);
    if (nul != INVALID_HANDLE_VALUE) CloseHandle(nul);

    int used = 0;
    char buf[4096];
    DWORD got;
    while (ReadFile(rd, buf, sizeof buf, &got, NULL) && got > 0) {
        if (out_size > 1 && used < out_size - 1) {
            int take = (int)got;
            if (take > out_size - 1 - used) take = out_size - 1 - used;
            memcpy(out + used, buf, take);
            used += take;
            out[used] = 0;
        }
    }
    CloseHandle(rd);
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 0;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);

    /* drop carriage returns so output parses like on Linux */
    char *w = out;
    for (char *r = out; *r; r++)
        if (*r != '\r') *w++ = *r;
    *w = 0;
    return (int)code;
}
