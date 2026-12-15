#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <commdlg.h>
#include <stdio.h>
#include <string.h>
#include "filedlg.h"

bool file_dialog(bool save, char *path, int size)
{
    char file[MAX_PATH] = "", dir[MAX_PATH] = "";
    snprintf(dir, sizeof dir, "%s", path);
    char *slash = strrchr(dir, '\\');
    if (slash) {
        snprintf(file, sizeof file, "%s", slash + 1);
        *slash = 0;
    } else {
        snprintf(file, sizeof file, "%s", path);
        dir[0] = 0;
    }
    OPENFILENAMEA o;
    memset(&o, 0, sizeof o);
    o.lStructSize = sizeof o;
    o.hwndOwner = GetActiveWindow();
    o.lpstrFilter = "m3pfix settings (*.txt)\0*.txt\0All files (*.*)\0*.*\0";
    o.lpstrFile = file;
    o.nMaxFile = sizeof file;
    o.lpstrInitialDir = dir[0] ? dir : NULL;
    o.lpstrDefExt = "txt";
    o.lpstrTitle = save ? "Save m3pfix settings" : "Load m3pfix settings";
    o.Flags = OFN_NOCHANGEDIR | OFN_PATHMUSTEXIST | (save ? OFN_OVERWRITEPROMPT : OFN_FILEMUSTEXIST);
    if (!(save ? GetSaveFileNameA(&o) : GetOpenFileNameA(&o))) return false;
    snprintf(path, size, "%s", file);
    return true;
}
