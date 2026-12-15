#ifndef M3PFIX_ZIPW_H
#define M3PFIX_ZIPW_H

#include <stdbool.h>
#include <stddef.h>

/* Tiny ZIP writer (no ZIP64, so the archive must stay below 4 GB; an M3 Pro backup is ~130 MB raw).
 * Entries are deflate-compressed with raylib's CompressData when that makes them smaller. */
typedef struct ZipW ZipW;

ZipW *zipw_open(const char *path);
bool zipw_add(ZipW *z, const char *name, const void *data, size_t len);
bool zipw_close(ZipW *z); /* writes the central directory; returns false if any write failed */

unsigned int crc32_buf(const void *data, size_t len);

#endif
