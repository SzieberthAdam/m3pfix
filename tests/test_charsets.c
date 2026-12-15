/* Self-test: table encoding must reproduce the factory bytes exactly, every preset must be valid. */
#include <stdio.h>
#include <string.h>
#include "charsets.h"
#include "md5.h"

static int fails;
#define CHECK(c, msg) do { if (!(c)) { printf("FAIL: %s\n", msg); fails++; } } while (0)

int main(void)
{
    char h[33], why[256];
    md5_hex("", 0, h);
    CHECK(strcmp(h, "d41d8cd98f00b204e9800998ecf8427e") == 0, "md5 of empty string");
    md5_hex("The quick brown fox jumps over the lazy dog", 43, h);
    CHECK(strcmp(h, "9e107d9d372bb6826bd81d3542a419d6") == 0, "md5 of fox sentence");

    CsTable t, back;
    unsigned char bytes[CS_TABLE_BYTES];
    cs_factory(t);
    cs_to_bytes(t, bytes);
    md5_hex(bytes, sizeof bytes, h);
    CHECK(strcmp(h, "690edca44b46f0ad37f53937d173d98b") == 0, "factory table bytes match FW1.1.1");
    CHECK(cs_validate(t, why, sizeof why) < 0, "factory table valid");
    CHECK(cs_from_bytes(bytes, back) && memcmp(back, t, sizeof t) == 0, "bytes round trip");

    for (int p = 0; p < CS_PRESET_COUNT; p++) {
        cs_apply_preset(t, p);
        int bad = cs_validate(t, why, sizeof why);
        if (bad >= 0) printf("preset %s: %s\n", CS_PRESETS[p].name, why);
        CHECK(bad < 0, "preset valid");
        if (CS_PRESETS[p].first[0]) CHECK(strcmp(t[0], CS_PRESETS[p].first[0]) == 0, "preset puts its code page first");
    }
    /* the presets that only repeat the start of the factory list must give the factory table byte for byte,
     * or m3pfix would report "modified code pages" and write the "always convert" code patch */
    {
        CsTable fac;
        cs_factory(fac);
        for (int p = 0; p < CS_PRESET_COUNT; p++) {
            bool prefix = true;
            for (int k = 0; k < 4 && CS_PRESETS[p].first[k]; k++)
                if (strcmp(CS_PRESETS[p].first[k], CS_FACTORY[k]) != 0) prefix = false;
            if (!prefix) continue;
            cs_apply_preset(t, p);
            if (memcmp(t, fac, sizeof t) != 0) printf("preset %s is not the factory table\n", CS_PRESETS[p].name);
            CHECK(memcmp(t, fac, sizeof t) == 0, "factory-like preset gives the factory table");
        }
    }
    for (int i = 0; i < CS_COMMON_COUNT; i++) {
        if (!cs_name_valid(CS_COMMON[i].name)) printf("common list: %s not accepted\n", CS_COMMON[i].name);
        CHECK(cs_name_valid(CS_COMMON[i].name), "common names known to the device");
    }
    CHECK(!cs_name_valid("CP1250X"), "unknown name rejected");
    CHECK(!cs_name_valid(""), "empty name rejected");
    CHECK(!cs_name_valid("CP1250;reboot"), "shell characters rejected");
    CHECK(cs_name_valid("cp1250"), "case-insensitive");

    cs_apply_preset(t, 1);
    printf("Central European preset: ");
    for (int i = 0; i < CS_SLOTS; i++) printf("%s%s", i ? ", " : "", t[i]);
    printf("\n%s\n", fails ? "SOME TESTS FAILED" : "ALL TESTS PASSED");
    return fails ? 1 : 0;
}
