/* Offline self-test of the fixed mods and the home order against a stock FW1.1.1 player file.
 * Usage: test_mods <path to stock player>   (e.g. ..\rootfs\out\usr\project\bin\player)
 * Checks every mod's factory bytes, the md5 of each patch applied alone (as designed in research/work/<id>/patch.json),
 * the home order round trip, and prints the masked md5 that identifies FW1.1.1. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "charsets.h"
#include "md5.h"
#include "mods.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { printf("FAIL: " __VA_ARGS__); printf("\n"); fails++; } } while (0)

int main(int argc, char **argv)
{
    if (argc < 2) { printf("usage: test_mods <stock player>\n"); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { printf("cannot open %s\n", argv[1]); return 2; }
    unsigned char *stock = malloc(PLAYER_SIZE + 1), *img = malloc(PLAYER_SIZE);
    size_t n = fread(stock, 1, PLAYER_SIZE + 1, f);
    fclose(f);
    if (n != PLAYER_SIZE) { printf("wrong size %zu\n", n); return 2; }
    char h[33];
    md5_hex(stock, PLAYER_SIZE, h);
    CHECK(strcmp(h, PLAYER_MD5_FACTORY) == 0, "not the stock player: %s", h);

    static const char *alone[MOD_COUNT] = {
        [MOD_ADB_MS] = "25da5db06e4f659756de8ad3f1e351a4",
        [MOD_LOCKSCREEN] = "dd64c5d9a3ca58020af8060c6790b9b0",
        [MOD_SCANWAIT] = "1484895407d701f3f8723e7196028bfa",
        [MOD_TOUCHWAKE] = "157684b946d1914f774958a532b62ef0",
        [MOD_SCANCANCEL] = "06a2dd617f522a9a866ff594aa736398",
        [MOD_SDMOUNT] = "f1b3af60fac27dbf35cad89600bd4210",
        [MOD_RESUME] = "db0b36b665a48ae53fe93872b04538f4",
        [MOD_SEEKWAIT] = "3674d14999b86374593e45cdbca4032a",
        [MOD_SKIPLIMIT] = "494e6057f727b29dd203ac1cfff848e1",
        [MOD_FOLDERLET] = "036d43019d800dcd382246e25a6c20a4",
        [MOD_BARMARKS] = "9df68465a570312e97d7d058973aab9b",
        [MOD_LETTERBAR] = "a7c78cc67382dde124e411699a4f4ca2",
        [MOD_LISTPAD] = "49a309a113495844986cc640c9cfd859",
        [MOD_UTF8] = "c46a27b055614d1c42347325a4a8b4bf",
        [MOD_EQGAIN] = "393f4d497c4701ab7298fdbc89df7ee0",
        [MOD_AUTOSAVE] = "c10e6b1f036288c6f6e96a6839cf1444",
        [MOD_CUEMULTI] = "eb1872ca61198851786021dd87d130ee",
        [MOD_CUEFOLDER] = "183a4b469b603f414a1746ad798fcebd",
        [MOD_NODELETE] = "1088384e513239f1311347570b01d6f8",
        [MOD_CUETRACKNO] = "5f43063b3e2f122391e3e8551d876a93",
        [MOD_BOTTOMTAP] = "80d527798900ac3b05ca1fbf412ee83c",
        [MOD_NOHOMESWIPE] = "61efbf0f0e0b05f751769664bcc1c6f2",
        [MOD_LOGFLUSH] = "031592a06ee0486a9a0228cf176a4c97",
        [MOD_COVERNOTE] = "35973ed498a156a138cc9feabd4451e7",
        [MOD_CLOCKKEEP] = "fe6d8e9c7e7297a0d6a2cc9462c8886b",
        [MOD_REPLAYGAIN] = "a9fecec1e4b569f5169c01084ecab058",
        [MOD_BITRATE] = "8b7da9230584f5deea7b44ef2d5a09ab",
        [MOD_FOLDERPIC] = "a2b5299928ff09eaaab2ba7a446550e1",
        [MOD_GAPLESS] = "a2f0d241c92fc3e1e0bc96acbc2f5e79",
    };

    /* no two patch ranges of different owners overlap (the B11 table and code, every mod edit, the home slots and stub,
     * the touch words): each byte of the file is claimed at most once */
    {
        unsigned char *owner = calloc(PLAYER_SIZE, 1), *z = malloc(PLAYER_SIZE);
        int clash = 0;
        for (int m = 0; m <= MOD_COUNT; m++) {
            memset(z, 0xff, PLAYER_SIZE);
            if (m < MOD_COUNT) {
                for (int i = 0; i < MODS[m].count; i++) memset(z + MODS[m].edits[i].off, 0, MODS[m].edits[i].len);
            } else { /* everything that is not a fixed mod: mask all, then give back the mods */
                mask_patch_regions(z);
                for (int k = 0; k < MOD_COUNT; k++)
                    for (int i = 0; i < MODS[k].count; i++) memset(z + MODS[k].edits[i].off, 0xff, MODS[k].edits[i].len);
            }
            for (size_t b = 0; b < PLAYER_SIZE; b++)
                if (z[b] == 0) {
                    if (owner[b]) { if (clash++ < 5) printf("overlap at file 0x%zx: %d and %d\n", b, owner[b] - 1, m); }
                    else owner[b] = (unsigned char)(m + 1);
                }
        }
        CHECK(clash == 0, "%d overlapping bytes between patches", clash);
        free(owner);
        free(z);
    }
    for (int m = 0; m < MOD_COUNT; m++) {
        CHECK(mod_state(stock, m) == 0, "%s: factory bytes do not match", MODS[m].id);
        memcpy(img, stock, PLAYER_SIZE);
        mod_write(img, m, true);
        CHECK(mod_state(img, m) == 1, "%s: not detected as on", MODS[m].id);
        md5_hex(img, PLAYER_SIZE, h);
        CHECK(strcmp(h, alone[m]) == 0, "%s alone: md5 %s, expected %s", MODS[m].id, h, alone[m]);
        mod_write(img, m, false);
        CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "%s: off does not restore the factory bytes", MODS[m].id);
    }


    /* touch limits: factory reads as 1,2,1,0; 7,7,8 is the B5 patch as designed; fling 2 is B5b as designed */
    int tv[TOUCH_COUNT], tb[TOUCH_COUNT];
    CHECK(touch_read(stock, tv) && touch_is_factory(tv), "touch: stock not read as factory (%d %d %d)", tv[0], tv[1], tv[2]);
    static const int b5[TOUCH_COUNT] = {7, 7, 8};
    memcpy(img, stock, PLAYER_SIZE);
    touch_write(img, b5);
    md5_hex(img, PLAYER_SIZE, h);
    CHECK(strcmp(h, "7db04a92b271800395938833ccfaf01c") == 0, "touch 7,7,8: md5 %s (B5 design)", h);
    CHECK(touch_read(img, tb) && memcmp(tb, b5, sizeof tb) == 0, "touch 7,7,8 does not read back");
    static const int b5b[TOUCH_COUNT] = {1, 2, 1, 2};
    memcpy(img, stock, PLAYER_SIZE);
    touch_write(img, b5b);
    md5_hex(img, PLAYER_SIZE, h);
    CHECK(strcmp(h, "0dcea25ec8dd90f30a38e73a005b6471") == 0, "fling 2: md5 %s (B5b design)", h);
    for (int i = 0; i < TOUCH_COUNT; i++)
        for (int v = TOUCH[i].min; v <= TOUCH[i].max; v++) {
            int w[TOUCH_COUNT];
            touch_factory(w);
            w[i] = v;
            touch_write(img, w);
            CHECK(touch_read(img, tb) && memcmp(tb, w, sizeof tb) == 0, "touch %d = %d does not read back", i, v);
        }
    touch_factory(tv);
    touch_write(img, tv);
    CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "touch factory values do not restore the factory bytes");

    unsigned char order[HOME_SLOTS], back[HOME_SLOTS];
    CHECK(home_read(stock, order) && home_is_factory(order), "F3: stock order not read as factory");
    static const unsigned char ex[HOME_SLOTS] = {3, 1, 2, 4, 5, 6, 7, 8};
    memcpy(img, stock, PLAYER_SIZE);
    home_write(img, ex);
    md5_hex(img, PLAYER_SIZE, h);
    CHECK(strcmp(h, "26e825056d0b8bf657b708052c3e3a5a") == 0, "F3 example: md5 %s", h);
    CHECK(home_read(img, back) && memcmp(back, ex, HOME_SLOTS) == 0, "F3: example order does not read back");
    static const unsigned char bad[HOME_SLOTS] = {1, 1, 2, 4, 5, 6, 7, 8};
    CHECK(!home_valid(bad), "F3: duplicate accepted");
    /* F12: empty slots anywhere, also between icons, and they read back in place */
    static const unsigned char gap[HOME_SLOTS] = {2, 0, 0, 3, 5, 0, 7, 0};
    CHECK(home_valid(gap), "F12: empty slot between icons rejected");
    memcpy(img, stock, PLAYER_SIZE);
    home_write(img, gap);
    CHECK(home_read(img, back) && memcmp(back, gap, HOME_SLOTS) == 0, "F12: order with gaps does not read back");
    static const unsigned char noset[HOME_SLOTS] = {1, 2, 3, 4, 6, 7, 8, 0};
    CHECK(!home_valid(noset), "F3: hidden Settings accepted");

    /* hidden items: empty slots at the end, title stub installed; factory order removes the stub again */
    static const unsigned char hid[HOME_SLOTS] = {3, 5, 1, 2, 0, 0, 0, 0};
    CHECK(home_valid(hid), "F3: valid hidden order rejected");
    memcpy(img, stock, PLAYER_SIZE);
    home_write(img, hid);
    CHECK(home_read(img, back) && memcmp(back, hid, HOME_SLOTS) == 0, "F3: hidden order does not read back");
    CHECK(memcmp(img + 0x130b28, "\xa1\x00\x02\x3c", 4) == 0, "F3: title stub not installed");
    home_factory(order);
    home_write(img, order);
    CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "F3: factory order does not restore the factory bytes");

    /* everything on at once, then masked: must equal the masked stock */
    char m0[33], m1[33];
    memcpy(img, stock, PLAYER_SIZE);
    mask_patch_regions(img);
    md5_hex(img, PLAYER_SIZE, m0);
    memcpy(img, stock, PLAYER_SIZE);
    for (int m = 0; m < MOD_COUNT; m++) mod_write(img, m, true);
    home_write(img, hid);
    touch_write(img, b5);
    CHECK(touch_read(img, tb) && memcmp(tb, b5, sizeof tb) == 0, "touch: lost when combined");
    for (int m = 0; m < MOD_COUNT; m++) CHECK(mod_state(img, m) == 1, "%s: lost when combined", MODS[m].id);
    CHECK(home_read(img, back) && memcmp(back, hid, HOME_SLOTS) == 0, "F3: lost when combined");
    md5_hex(img, PLAYER_SIZE, h);
    printf("all mods + example order: md5 %s\n", h);
    mask_patch_regions(img);
    md5_hex(img, PLAYER_SIZE, m1);
    CHECK(strcmp(m0, m1) == 0, "masked md5 differs: %s vs %s", m0, m1);
    printf("masked md5: %s (PLAYER_MD5_MASKED is %s)\n", m0, PLAYER_MD5_MASKED);
    CHECK(strcmp(m0, PLAYER_MD5_MASKED) == 0, "update PLAYER_MD5_MASKED in charsets.h");

    printf(fails ? "%d FAILED\n" : "all mod tests passed\n", fails);
    return fails ? 1 : 0;
}
