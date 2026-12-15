#ifndef M3PFIX_RESOURCES_H
#define M3PFIX_RESOURCES_H

#include <stdbool.h>
#include <stddef.h>

/* m3pfix is one .exe: the default files of resources/ in the repository are built into it (src/m3pfix.rc).
 * A file of the same name next to m3pfix.exe wins over the built-in copy, so a user can change one without
 * rebuilding.
 *
 * res_load returns the file's bytes plus a NUL (free() them), or NULL if the name is unknown and no file exists;
 * *from_file tells where it came from. */
unsigned char *res_load(const char *name, size_t *len, bool *from_file);

/* The folder of m3pfix.exe, with a trailing backslash. */
void res_exe_dir(char *out, int size);

#endif
