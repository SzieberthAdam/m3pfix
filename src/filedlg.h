#ifndef M3PFIX_FILEDLG_H
#define M3PFIX_FILEDLG_H

#include <stdbool.h>

/* The Windows Open / Save As dialog for m3pfix settings files (*.txt), modal over the m3pfix window.
 * path holds the suggested file on entry (its folder is where the dialog opens) and the chosen file on return.
 * Returns false if the user cancelled. Kept apart from main.c because windows.h and raylib.h clash. */
bool file_dialog(bool save, char *path, int size);

#endif
