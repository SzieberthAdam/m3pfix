/* Offline check of the menu language change (language.c) on a copy of the player's song.db:
 *   test_language <song.db> <out.db> <value>
 * writes the changed copy; check it with any SQLite tool (PRAGMA integrity_check; SELECT * FROM LANGUAGE). */
#include <stdio.h>
#include <stdlib.h>
#include "language.h"

int main(int argc, char **argv)
{
    if (argc < 4) { printf("usage: test_language <song.db> <out.db> <value>\n"); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { printf("cannot read %s\n", argv[1]); return 1; }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    unsigned char *db = malloc((size_t)n);
    if (!db || fread(db, 1, (size_t)n, f) != (size_t)n) { printf("read error\n"); return 1; }
    fclose(f);
    char err[300];
    if (!lang_patch_image(db, (size_t)n, atoi(argv[3]), err, sizeof err)) { printf("error: %s\n", err); return 1; }
    f = fopen(argv[2], "wb");
    if (!f || fwrite(db, 1, (size_t)n, f) != (size_t)n || fclose(f) != 0) { printf("write error\n"); return 1; }
    printf("ok\n");
    return 0;
}
