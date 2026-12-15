/* Run one shell command on the player through the built-in client and print the result. */
#include <stdio.h>
#include "device.h"
int main(int argc, char **argv)
{
    char err[512];
    static char out[65536];
    int rc = -1;
    if (argc < 2 || !dev_init(err, sizeof err)) { printf("init: %s\n", argc < 2 ? "usage: test_sh <cmd>" : err); return 1; }
    if (!dev_shell(argv[1], out, sizeof out, &rc, err, sizeof err)) { printf("error: %s\n", err); return 1; }
    printf("%s[rc=%d via %s]\n", out, rc, dev_backend_name());
    return 0;
}
