/* Transport self-test: push random data of awkward sizes to the RAM disk, compare the device's md5,
 * pull it back, compare bytes, delete. Touches only /tmp/m3pfix_pushtest.bin. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "device.h"
#include "md5.h"

int main(void)
{
    char err[512], out[1024];
    int rc, fails = 0;
    if (!dev_init(err, sizeof err)) { printf("init: %s\n", err); return 1; }
    printf("backend: %s\n", dev_backend_name());
    size_t sizes[] = {0, 1, 4088, 4089, 8176, 65536, 300001};
    for (int k = 0; k < 7; k++) {
        size_t n = sizes[k];
        unsigned char *buf = malloc(n + 1);
        for (size_t i = 0; i < n; i++) buf[i] = (unsigned char)(rand() >> 3);
        char h[33];
        md5_hex(buf, n, h);
        bool ok = dev_push(buf, n, "/tmp/m3pfix_pushtest.bin", err, sizeof err) &&
                  dev_shell("md5sum /tmp/m3pfix_pushtest.bin | cut -d' ' -f1", out, sizeof out, &rc, err, sizeof err) &&
                  strncmp(out, h, 32) == 0;
        unsigned char *back = NULL;
        size_t bl = 0;
        ok = ok && dev_pull("/tmp/m3pfix_pushtest.bin", &back, &bl, err, sizeof err) && bl == n && memcmp(back, buf, n) == 0;
        printf("%7zu bytes: %s %s\n", n, ok ? "OK" : "FAIL", ok ? "" : err);
        fails += !ok;
        free(buf);
        free(back);
    }
    dev_shell("rm -f /tmp/m3pfix_pushtest.bin; ls /tmp", out, sizeof out, &rc, err, sizeof err);
    printf("/tmp now: %s", out);
    return fails ? 1 : 0;
}
