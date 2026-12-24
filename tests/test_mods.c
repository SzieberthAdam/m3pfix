/* Offline self-test of the fixed mods and the home order against a stock FW1.1.1 player file.
 * Usage: test_mods <path to stock player>   (e.g. ..\rootfs\out\usr\project\bin\player)
 * Checks every mod's factory bytes, the md5 of each patch applied alone (as designed in research/work/<id>/patch.json),
 * the home order round trip, and prints the masked md5 that identifies FW1.1.1. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "charsets.h"
#include "md5.h"
#include "eq.h"
#include "mods.h"
#include "datetime.h"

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
        [MOD_COVERFAST] = "348b9cc8ba3fae112b03465f9f16c2c1",
        [MOD_LOCKROW] = "71376f44c620f61e238b1ef953ca9d4b",
        [MOD_WAKENP] = "d54337bcd475598f94d6c2d75f3b4201",
        [MOD_RESUMEPAUSE] = "78741579783c7faf62fb408a390d7497",
        [MOD_SEEKCLICK] = "ed5822610f6e2138f23f91634e063625",
        [MOD_SEEKPOS] = "9a21e62b8ea83c27b27fd930e0d6f541",
        [MOD_SHUFFLEGAP] = "949a423012cf5b67305545b2b20d9184",
        [MOD_REPLAYGAIN] = "a9fecec1e4b569f5169c01084ecab058",
        [MOD_BITRATE] = "8b7da9230584f5deea7b44ef2d5a09ab",
        [MOD_FOLDERPIC] = "a2b5299928ff09eaaab2ba7a446550e1",
        [MOD_GAPLESS] = "e379bab39ee85ca4940e79f5a0d24a79",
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
                for (int k = 0; k < MODS[m].old_count; k++) /* a mod's older versions are its own bytes too */
                    for (int i = 0; i < MODS[m].old[k].count; i++)
                        memset(z + MODS[m].old[k].edits[i].off, 0, MODS[m].old[k].edits[i].len);
            } else { /* everything that is not a fixed mod: mask all, then give back the mods */
                mask_patch_regions(z);
                for (int k = 0; k < MOD_COUNT; k++)
                    for (int i = 0; i < MODS[k].count; i++) memset(z + MODS[k].edits[i].off, 0xff, MODS[k].edits[i].len);
                for (int k = 0; k < MOD_COUNT; k++)
                    for (int o = 0; o < MODS[k].old_count; o++)
                        for (int i = 0; i < MODS[k].old[o].count; i++)
                            memset(z + MODS[k].old[o].edits[i].off, 0xff, MODS[k].old[o].edits[i].len);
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
        /* every released older version: its factory bytes are stock, it reads as "older", and a write turns it
         * into the current version (on) or into the factory file (off) */
        for (int k = 0; k < MODS[m].old_count; k++) {
            const ModOld *o = &MODS[m].old[k];
            memcpy(img, stock, PLAYER_SIZE);
            for (int i = 0; i < o->count; i++) {
                CHECK(memcmp(stock + o->edits[i].off, o->edits[i].orig, o->edits[i].len) == 0,
                      "%s %s: factory bytes do not match", MODS[m].id, o->release);
                memcpy(img + o->edits[i].off, o->edits[i].repl, o->edits[i].len);
            }
            CHECK(mod_state(img, m) == 2, "%s %s: not recognised as the older version", MODS[m].id, o->release);
            unsigned char *up = malloc(PLAYER_SIZE);
            memcpy(up, img, PLAYER_SIZE);
            mod_write(up, m, true);
            md5_hex(up, PLAYER_SIZE, h);
            CHECK(mod_state(up, m) == 1 && strcmp(h, alone[m]) == 0, "%s %s: not updated to the current version",
                  MODS[m].id, o->release);
            mod_write(img, m, false);
            CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "%s %s: off does not restore the factory bytes",
                  MODS[m].id, o->release);
            free(up);
        }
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

    /* F25 date and time: factory reads as off; every choice in several languages reads back; off restores */
    {
        DtFormat d, r;
        CHECK(dt_read(stock, &r) && !r.on, "F25: stock not read as off");
        static const char *const langs[] = {"en", "hu", "zh_CN", "ko", "de", "el"};
        int bad = 0;
        for (int l = 0; l < 6; l++)
            for (int date = -1; date < DT_DATES; date++)
                for (int bits = 0; bits < 16; bits++)
                    for (int hours = 0; hours < 3; hours++) {
                        dt_for_language(&d, langs[l]);
                        d.date = date; d.weekday = bits & 1; d.ampm = bits & 2; d.lock_sec = bits & 4; d.bar_sec = bits & 8;
                        d.hours = hours;
                        memcpy(img, stock, PLAYER_SIZE);
                        dt_write(img, &d);
                        if (!dt_read(img, &r) || !dt_equal(&d, &r) || !dt_equal(&r, &d)) bad++;
                    }
        CHECK(bad == 0, "F25: %d choices do not read back", bad);
        dt_off(&d);
        dt_write(img, &d);
        CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "F25: off does not restore the factory bytes");
    }

    /* The Slider block (F9's switches, F24's file rows with the letter bar off): nothing without F9; every mask reads
     * back and, with the words normalized, F9 and F24 read as on; F9 off restores the factory bytes; the letter bar
     * word alone, or a changed F9 byte, reads as unknown */
    {
        unsigned char *norm = malloc(PLAYER_SIZE);
        memcpy(img, stock, PLAYER_SIZE);
        slider_write(img, SL_NOBAR | SL_NOSLIDER);
        CHECK(memcmp(img, stock, PLAYER_SIZE) == 0 && slider_read(img) == 0, "Slider block: written without F9");
        mod_write(img, MOD_BARMARKS, true);
        marquee_write(img, MARQUEE_ALL);
        static const int MASKS[] = {0, SL_NOHL, SL_NOSLIDER, SL_NOHL | SL_NOSLIDER, SL_NOBAR, SL_NOBAR | SL_NOSLIDER, SL_NOBAR | SL_NOHL};
        int bad = 0;
        for (unsigned k = 0; k < sizeof MASKS / sizeof *MASKS; k++) {
            slider_write(img, MASKS[k]);
            int want = MASKS[k] & SL_NOBAR ? MASKS[k] & ~SL_NOHL : MASKS[k];
            if (k == 0) {   /* F9 as written before the slider redraw: older */
                memcpy(norm, img, PLAYER_SIZE);
                mod_write(norm, MOD_BARMARKS, true);
                memcpy(norm + 0x29d7b0, stock + 0x29d7b0, 32);
                if (slider_read(norm) != SL_OLD) { printf("  F9 without the redraw: read %d\n", slider_read(norm)); bad++; }
            }
            memcpy(norm, img, PLAYER_SIZE);
            slider_normalize(norm);
            bool nobar = MASKS[k] & SL_NOBAR;
            if (slider_read(img) != want || mod_state(norm, MOD_BARMARKS) != 1 || marquee_read(norm) != MARQUEE_ALL ||
                img[0x29eaf8] != (nobar ? 0xf4 : 0xe4) || img[0x64b70] != (nobar ? 0x50 : 0x3b) ||
                img[0x29676c] != (nobar ? 0x5c : 0x08)) {
                printf("  mask %d: read %d\n", MASKS[k], slider_read(img)); bad++;
            }
        }
        CHECK(bad == 0, "Slider block: %d masks do not read back", bad);
        slider_write(img, SL_NOBAR);
        img[0x29d6ec] ^= 1;
        memcpy(norm, img, PLAYER_SIZE);
        slider_normalize(norm);
        CHECK(mod_state(norm, MOD_BARMARKS) == -1, "Slider block: a changed F9 byte reads as known");
        img[0x29d6ec] ^= 1;
        mod_write(img, MOD_BARMARKS, false);
        CHECK(slider_read(img) == -1, "Slider block: the letter bar word without F9 reads as known");
        slider_write(img, 0);
        marquee_write(img, 0);
        CHECK(memcmp(img, stock, PLAYER_SIZE) == 0 && slider_read(img) == 0, "Slider block: F9 off does not restore the factory bytes");
        free(norm);
    }

    /* F30 screen-off time: factory {0, 0}; every pair of choices reads back; {0, 0} restores; the example of
     * patch.json (battery the player's, charger never); a changed code byte or an unknown value reads as unknown */
    {
        int v[2], w[2];
        CHECK(scroff_read(stock, v) == 0 && !v[0] && !v[1], "F30: stock not read as factory");
        int bad = 0;
        for (int i = 0; i < SCROFF_CHOICE_COUNT; i++)
            for (int j = 0; j < SCROFF_CHOICE_COUNT; j++) {
                memcpy(img, stock, PLAYER_SIZE);
                w[0] = SCROFF_CHOICES[i]; w[1] = SCROFF_CHOICES[j];
                scroff_write(img, w);
                int r = scroff_read(img, v);
                if (r != (w[0] || w[1] ? 1 : 0) || v[0] != w[0] || v[1] != w[1]) bad++;
            }
        CHECK(bad == 0, "F30: %d pairs do not read back", bad);
        w[0] = 0; w[1] = SCROFF_NEVER;
        memcpy(img, stock, PLAYER_SIZE);
        scroff_write(img, w);
        md5_hex(img, PLAYER_SIZE, h);
        CHECK(strcmp(h, "1afc6e50fcd3c878c96a26a8e133cd61") == 0, "F30 example: md5 %s (patch.json)", h);
        img[0x7dcb8] ^= 1;
        CHECK(scroff_read(img, v) == -1, "F30: a changed code byte reads as known");
        img[0x7dcb8] ^= 1;
        w[0] = 0; w[1] = 0;
        scroff_write(img, w);
        CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "F30: {0, 0} does not restore the factory bytes");
    }
    {   /* F30's first form (no 5 s added): read as older with its values; the write replaces it */
        FILE *pf = fopen("research/work/F30/prev_cave_1.hex", "r");
        char hx[1000] = "";
        if (pf) { if (!fgets(hx, sizeof hx, pf)) hx[0] = 0; fclose(pf); }
        unsigned n = (unsigned)strlen(hx) / 2;
        CHECK(n == 256, "F30: prev_cave_1.hex not read (%u)", n);
        int v[2], w[2] = {10, SCROFF_NEVER};
        memcpy(img, stock, PLAYER_SIZE);
        scroff_write(img, w);
        memcpy(img + 0x7dcb4, stock + 0x7dcb4, 284);
        for (unsigned k = 0; k < n; k++) { unsigned b; sscanf(hx + 2 * k, "%2x", &b); img[0x7dcb4 + k] = (unsigned char)b; }
        memcpy(img + 0x7ddb4, "\x0a\x00\x00\x00\xff\x7f\x00\x00", 8);
        CHECK(scroff_read(img, v) == 2 && v[0] == 10 && v[1] == SCROFF_NEVER, "F30: the first form is not read as older");
        scroff_write(img, w);
        CHECK(scroff_read(img, v) == 1 && v[0] == 10 && v[1] == SCROFF_NEVER, "F30: the write does not replace the first form");
        memcpy(img + 0x7dcb4, stock + 0x7dcb4, 284);
        for (unsigned k = 0; k < n; k++) { unsigned b; sscanf(hx + 2 * k, "%2x", &b); img[0x7dcb4 + k] = (unsigned char)b; }
        memcpy(img + 0x7ddb4, "\x0a\x00\x00\x00\xff\x7f\x00\x00", 8);
        memcpy(img + 0x691d0, stock + 0x691d0, 4);
        CHECK(scroff_read(img, v) == -1, "F30: the first form without its timer_cb site reads as known");
        w[0] = w[1] = 0;
        scroff_write(img, w);
        CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "F30: {0, 0} does not restore the factory bytes over the first form");
    }

    /* the slider hold: factory 0; every choice reads back; 0 restores; a changed code byte reads as unknown; the first
     * form of hold_tick reads as older with its ticks */
    {
        bool hold_old;
        memcpy(img, stock, PLAYER_SIZE);
        CHECK(hold_read(img, &hold_old) == 0, "hold: stock not read as factory");
        int bad = 0;
        for (int i = 0; i < HOLD_CHOICE_COUNT; i++) {
            hold_write(img, HOLD_CHOICES[i]);
            if (hold_read(img, &hold_old) != HOLD_CHOICES[i]) bad++;
            if (HOLD_CHOICES[i] == HOLD_ALWAYS && (img[0x293530] != 0x06 || img[0x293533] != 0x10)) bad++;
        }
        CHECK(bad == 0, "hold: %d choices do not read back", bad);
        CHECK(HOLD_ALWAYS > 0, "hold: HOLD_ALWAYS must not look like the unknown -1 or the factory 0");
        hold_write(img, HOLD_DEFAULT);
        img[0x76e2c] ^= 1;
        CHECK(hold_read(img, &hold_old) == -1, "hold: a changed code byte reads as known");
        img[0x76e2c] ^= 1;
        {
            FILE *pf = fopen("research/work/F9/prev_hold_b_1.hex", "r");
            char hx[1000] = "";
            if (pf) { if (!fgets(hx, sizeof hx, pf)) hx[0] = 0; fclose(pf); }
            unsigned n = (unsigned)strlen(hx) / 2;
            CHECK(n == 184, "hold: prev_hold_b_1.hex not read (%u)", n);
            hold_write(img, 30);
            memcpy(img + 0xb0008, stock + 0xb0008, 196);
            for (unsigned k = 0; k < n; k++) { unsigned b; sscanf(hx + 2 * k, "%2x", &b); img[0xb0008 + k] = (unsigned char)b; }
            CHECK(hold_read(img, &hold_old) == 30 && hold_old, "hold: the first form is not read as older");
            hold_write(img, 30);
            CHECK(hold_read(img, &hold_old) == 30 && !hold_old, "hold: the write does not replace the first form");
        }
        hold_write(img, 0);
        CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "hold: 0 does not restore the factory bytes");
    }

    /* F27 lock screen: factory 0; each choice reads back; 0 restores; F25's first form reads as older */
    {
        CHECK(lockui_read(stock) == 0, "F27: stock not read as factory");
        for (int k = 0; k <= 3; k++) {
            memcpy(img, stock, PLAYER_SIZE);
            lockui_write(img, k);
            CHECK(lockui_read(img) == k, "F27: %d does not read back (%d)", k, lockui_read(img));
            lockui_write(img, 0);
            CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "F27: 0 does not restore the factory bytes");
        }
        DtFormat d, r;
        dt_for_language(&d, "hu");
        memcpy(img, stock, PLAYER_SIZE);
        dt_write(img, &d);
        CHECK(dt_read(img, &r) && dt_equal(&d, &r) && !r.old, "F25: not read back as current");
        memcpy(img + 0x269e58, stock + 0x269e58, 4); /* face 0's time box as stock: the first form */
        CHECK(dt_read(img, &r) && dt_equal(&d, &r) && r.old, "F25: the first form is not read as older");
    }

    /* F26: home item 9 (the instant lock screen) reads back with its blocks and the common part; without item 9 the
     * blocks are factory again */
    {
        static const unsigned char lk[HOME_SLOTS] = {1, 2, 3, 9, 5, 6, 0, 8};
        static char titles[LOCK_PLACES][LOCK_TITLE_BYTES];
        unsigned char back9[HOME_SLOTS];
        for (int k = 0; k < LOCK_PLACES; k++) snprintf(titles[k], sizeof titles[k], "Lock %d", k);
        memcpy(img, stock, PLAYER_SIZE);
        CHECK(home_valid(lk), "F26: an order with item 9 is not valid");
        home_write(img, lk);
        CHECK(!home_read(img, back9), "F26: item 9 read back without the common part");
        lock_common_write(img, true, titles);
        CHECK(home_read(img, back9) && memcmp(back9, lk, HOME_SLOTS) == 0, "F26: item 9 does not read back");
        CHECK(lock_common_present(img), "F26: the common part is not found");
        unsigned char fo[HOME_SLOTS];
        home_factory(fo);
        home_write(img, fo);
        lock_common_write(img, false, titles);
        CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "F26: the factory order does not restore the factory bytes");
    }

    /* F24 scrolling texts: factory reads 0; mask 15 is research/work/F24/patch.json; every mask reads back; 0 restores */
    CHECK(marquee_read(stock) == 0, "F24: stock not read as off");
    memcpy(img, stock, PLAYER_SIZE);
    marquee_write(img, MARQUEE_ALL);
    md5_hex(img, PLAYER_SIZE, h);
    CHECK(strcmp(h, "644ebe950e2be5a728cd73d80069df69") == 0, "F24 all on: md5 %s (patch.json)", h);
    for (int mk = 0; mk <= MARQUEE_ALL; mk++) {
        marquee_write(img, mk);
        CHECK(marquee_read(img) == mk, "F24: mask %d does not read back (%d)", mk, marquee_read(img));
    }
    marquee_write(img, MARQUEE_NOWPLAYING | MARQUEE_FILES);
    {   /* the first form: the Now Playing part without the layout words reads as older */
        memcpy(img + 0x18aae4u, stock + 0x18aae4u, 4); /* the second form: no height word */
        CHECK(marquee_read(img) == (MARQUEE_NOWPLAYING | MARQUEE_FILES | MARQUEE_OLD), "F24: the second form is not read as older");
        static const unsigned np_off[5] = {0x1935c4u, 0x1935ccu, 0x1939a4u, 0x18aae0u, 0x18aae4u};
        for (int k = 0; k < 5; k++) memcpy(img + np_off[k], stock + np_off[k], 4);
        CHECK(marquee_read(img) == (MARQUEE_NOWPLAYING | MARQUEE_FILES | MARQUEE_OLD), "F24: the first form is not read as older");
        marquee_write(img, MARQUEE_FILES);
        CHECK(marquee_read(img) == MARQUEE_FILES, "F24: files only after the first form");
    }
    {   /* the third form (window 0x14, every ancestor repainted): read as older, any mask */
        FILE *pf = fopen("research/work/F24/prev_cave_3.hex", "r");
        char hx[4000] = "";
        if (pf) { if (!fgets(hx, sizeof hx, pf)) hx[0] = 0; fclose(pf); }
        unsigned n = (unsigned)strlen(hx) / 2;
        CHECK(n == 1324, "F24: prev_cave_3.hex not read (%u)", n);
        marquee_write(img, MARQUEE_NOWPLAYING | MARQUEE_FILES);
        for (unsigned k = 0; k < n; k++) { unsigned b; sscanf(hx + 2 * k, "%2x", &b); img[0x93e68 + k] = (unsigned char)b; }
        img[0x94390] = MARQUEE_NOWPLAYING | MARQUEE_FILES;
        {
            FILE *pf2 = fopen("research/work/F24/prev_cave2_3.hex", "r");
            char h2[1000] = "";
            if (pf2) { if (!fgets(h2, sizeof h2, pf2)) h2[0] = 0; fclose(pf2); }
            for (unsigned k = 0; k < 424 && h2[2 * k]; k++) { unsigned b; sscanf(h2 + 2 * k, "%2x", &b); img[0x122710 + k] = (unsigned char)b; }
        }
        memcpy(img + 0x93e68 + n, stock + 0x93e68 + n, 1332 - n); /* the third form's cave was shorter */
        memcpy(img + 0x76d64, stock + 0x76d64, 200);                   /* ... and had no third cave */
        CHECK(marquee_read(img) == (MARQUEE_NOWPLAYING | MARQUEE_FILES | MARQUEE_OLD), "F24: the third form is not read as older (%d)", marquee_read(img));
        marquee_write(img, MARQUEE_FILES);
        CHECK(marquee_read(img) == MARQUEE_FILES, "F24: files only after the third form");
    }
    {   /* the fifth form (text views of every window blit again, no alphabet bar over a moving row): read as older */
        FILE *pf = fopen("research/work/F24/prev_cave3_5.hex", "r");
        char hx[1000] = "";
        if (pf) { if (!fgets(hx, sizeof hx, pf)) hx[0] = 0; fclose(pf); }
        unsigned n = (unsigned)strlen(hx) / 2;
        CHECK(n == 124, "F24: prev_cave3_5.hex not read (%u)", n);
        marquee_write(img, MARQUEE_NOWPLAYING | MARQUEE_FILES);
        for (unsigned k = 0; k < n; k++) { unsigned b; sscanf(hx + 2 * k, "%2x", &b); img[0x76d64 + k] = (unsigned char)b; }
        memcpy(img + 0x76d64 + n, stock + 0x76d64 + n, 200 - n); /* its third cave was shorter */
        memcpy(img + 0x64adc, stock + 0x64adc, 440);               /* ... it had no fourth cave */
        memcpy(img + 0x293528, stock + 0x293528, 8);               /* ... and no slv_draw site */
        memcpy(img + 0x29f19c, stock + 0x29f19c, 4);               /* ... nor f24_blit's sites */
        memcpy(img + 0x29f250, stock + 0x29f250, 4);
        CHECK(marquee_read(img) == (MARQUEE_NOWPLAYING | MARQUEE_FILES | MARQUEE_OLD), "F24: the fifth form is not read as older (%d)", marquee_read(img));
        marquee_write(img, MARQUEE_FILES | MARQUEE_OTHER);
        CHECK(marquee_read(img) == (MARQUEE_FILES | MARQUEE_OTHER), "F24: files and other after the fifth form");
    }
    {   /* the sixth form (the first f24_bar, no name box word): read as older */
        FILE *pf = fopen("research/work/F24/prev_cave4_6.hex", "r");
        char hx[1000] = "";
        if (pf) { if (!fgets(hx, sizeof hx, pf)) hx[0] = 0; fclose(pf); }
        unsigned n = (unsigned)strlen(hx) / 2;
        CHECK(n == 316, "F24: prev_cave4_6.hex not read (%u)", n);
        marquee_write(img, MARQUEE_NOWPLAYING | MARQUEE_FILES);
        memcpy(img + 0x64adc, stock + 0x64adc, 440);
        for (unsigned k = 0; k < n; k++) { unsigned b; sscanf(hx + 2 * k, "%2x", &b); img[0x64adc + k] = (unsigned char)b; }
        memcpy(img + 0x29eaf8, stock + 0x29eaf8, 4);
        memcpy(img + 0x29f19c, stock + 0x29f19c, 4); /* f24_blit's sites: factory */
        memcpy(img + 0x29f250, stock + 0x29f250, 4);
        memcpy(img + 0x293528, "\xb7\x92\x11\x0c\x38\x00\xc2\x8f", 8); /* f24_bar's site in slv_draw */
        CHECK(marquee_read(img) == (MARQUEE_NOWPLAYING | MARQUEE_FILES | MARQUEE_OLD), "F24: the sixth form is not read as older (%d)", marquee_read(img));
        memcpy(img + 0x293528, stock + 0x293528, 8);
        CHECK(marquee_read(img) == -1, "F24: the sixth form without its slv_draw site reads as known");
    }
    {   /* the seventh form (f24_bar with BAR_SHOWN, the name box word): read as older; the write restores slv_draw */
        FILE *pf = fopen("research/work/F24/prev_cave4_7.hex", "r");
        char hx[1000] = "";
        if (pf) { if (!fgets(hx, sizeof hx, pf)) hx[0] = 0; fclose(pf); }
        unsigned n = (unsigned)strlen(hx) / 2;
        CHECK(n == 388, "F24: prev_cave4_7.hex not read (%u)", n);
        marquee_write(img, MARQUEE_NOWPLAYING | MARQUEE_FILES);
        memcpy(img + 0x64adc, stock + 0x64adc, 440);
        for (unsigned k = 0; k < n; k++) { unsigned b; sscanf(hx + 2 * k, "%2x", &b); img[0x64adc + k] = (unsigned char)b; }
        memcpy(img + 0x29f19c, stock + 0x29f19c, 4);
        memcpy(img + 0x29f250, stock + 0x29f250, 4);
        memcpy(img + 0x293528, "\xb7\x92\x11\x0c\x38\x00\xc2\x8f", 8);
        CHECK(marquee_read(img) == (MARQUEE_NOWPLAYING | MARQUEE_FILES | MARQUEE_OLD), "F24: the seventh form is not read as older (%d)", marquee_read(img));
        marquee_write(img, MARQUEE_FILES);
        CHECK(marquee_read(img) == MARQUEE_FILES && !memcmp(img + 0x293528, stock + 0x293528, 8), "F24: the write after the seventh form");
    }
    {   /* the eighth form (the first f24_blit): read as older */
        FILE *pf = fopen("research/work/F24/prev_cave4_8.hex", "r");
        char hx[1000] = "";
        if (pf) { if (!fgets(hx, sizeof hx, pf)) hx[0] = 0; fclose(pf); }
        unsigned n = (unsigned)strlen(hx) / 2;
        CHECK(n == 188, "F24: prev_cave4_8.hex not read (%u)", n);
        marquee_write(img, MARQUEE_NOWPLAYING | MARQUEE_FILES);
        for (unsigned k = 0; k < n; k++) { unsigned b; sscanf(hx + 2 * k, "%2x", &b); img[0x64adc + k] = (unsigned char)b; }
        CHECK(marquee_read(img) == (MARQUEE_NOWPLAYING | MARQUEE_FILES | MARQUEE_OLD), "F24: the eighth form is not read as older (%d)", marquee_read(img));
    }
    marquee_write(img, MARQUEE_FILES);
    memcpy(img + 0x29eaf8, stock + 0x29eaf8, 4); /* the file rows' name box word still factory: an older form */
    CHECK(marquee_read(img) == (MARQUEE_FILES | MARQUEE_OLD), "F24: files without the name box word not read as older");
    marquee_write(img, MARQUEE_OTHER);
    CHECK(marquee_read(img) == MARQUEE_OTHER && !memcmp(img + 0x29eaf8, stock + 0x29eaf8, 4), "F24: other only keeps the factory name box");
    img[0x29eaf8] ^= 1;
    CHECK(marquee_read(img) == -1, "F24: a changed name box word without the files part reads as F24");
    img[0x29eaf8] ^= 1;
    marquee_write(img, MARQUEE_NOWPLAYING | MARQUEE_FILES);
    img[0x94000] ^= 1; /* a byte of the code changed: not F24 */
    CHECK(marquee_read(img) == -1, "F24: a changed code byte still reads as F24");
    img[0x94000] ^= 1;
    marquee_write(img, 0);
    CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "F24: mask 0 does not restore the factory bytes");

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

    /* F4: the EQ presets read from the stock player are the factory ones, and writing them back changes nothing */
    {
        EqSet ef, er;
        eq_factory(&ef);
        er = ef;
        eq_read(stock, &er);
        CHECK(eq_curves_equal(&ef, &er), "F4: the stock EQ presets differ from eq_factory");
        memcpy(img, stock, PLAYER_SIZE);
        eq_write(img, &ef);
        CHECK(memcmp(img, stock, PLAYER_SIZE) == 0, "F4: writing the factory EQ changes the player");
        ef.preset[0].gain[2] = 6;
        ef.preset[3].freq[1] = 1250;
        eq_write(img, &ef);
        eq_read(img, &er);
        CHECK(eq_curves_equal(&ef, &er), "F4: an EQ change does not read back");
        char why[200];
        CHECK(eq_valid(&ef, why, sizeof why), "F4: %s", why);
        snprintf(ef.preset[1].name, sizeof ef.preset[1].name, "Bass & more");
        CHECK(!eq_valid(&ef, why, sizeof why), "F4: a name with & passed");
    }

    /* everything on at once, then masked: must equal the masked stock */
    char m0[33], m1[33];
    memcpy(img, stock, PLAYER_SIZE);
    mask_patch_regions(img);
    md5_hex(img, PLAYER_SIZE, m0);
    memcpy(img, stock, PLAYER_SIZE);
    for (int m = 0; m < MOD_COUNT; m++) mod_write(img, m, true);
    home_write(img, hid);
    touch_write(img, b5);
    marquee_write(img, MARQUEE_FILES | MARQUEE_NOWPLAYING);
    {
        DtFormat d;
        dt_for_language(&d, "hu");
        dt_write(img, &d);
    }
    {
        EqSet e;
        eq_factory(&e);
        e.preset[6].gain[4] = -2.5f;
        eq_write(img, &e); /* the EQ bytes are masked too */
    }
    CHECK(touch_read(img, tb) && memcmp(tb, b5, sizeof tb) == 0, "touch: lost when combined");
    CHECK(marquee_read(img) == (MARQUEE_FILES | MARQUEE_NOWPLAYING), "F24: lost when combined");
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
