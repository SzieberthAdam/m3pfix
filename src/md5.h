#ifndef M3PFIX_MD5_H
#define M3PFIX_MD5_H

#include <stddef.h>
#include <stdint.h>

/* Compute the MD5 of a buffer and write it as 32 lowercase hex digits plus NUL. */
void md5_hex(const void *data, size_t len, char out[33]);

#endif
