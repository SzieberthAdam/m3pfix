#ifndef M3PFIX_CHARSETS_H
#define M3PFIX_CHARSETS_H

#include <stdbool.h>
#include <stddef.h>

/* The `charsets` table in /usr/project/bin/player (FW1.1.1): 21 fixed slots of 24 bytes,
 * each a NUL-terminated encoding name. ansi2utf8() tries them top to bottom on every tag that
 * is not valid UTF-8 and keeps the first one that converts the whole text without error. */
#define CS_SLOTS 21
#define CS_SLOT_SIZE 24
#define CS_NAME_MAX (CS_SLOT_SIZE - 1)
#define CS_TABLE_BYTES (CS_SLOTS * CS_SLOT_SIZE)
#define CS_TABLE_FILE_OFFSET 0x6ce538u /* virtual 0xade538, .data */

/* charsetConvert() only converts a non-UTF-8 text when more than half of its bytes are non-ASCII
 * (a rule for Chinese text), so European titles with a few accents are passed on raw and drawn with
 * a tiny fallback font. This 4-byte code patch makes it always call ansi2utf8():
 * 0x53a21c `lw $v1,0x48($fp)` -> `b 0x53a2c4` (the ansi2utf8 call); the delay slot is a harmless lw. */
#define CODE_FILE_OFFSET 0x13a21cu
#define CODE_BYTES 4
#define CODE_ORIG "\x48\x00\xc3\x8f"
#define CODE_NEW "\x29\x00\x00\x10"

/* The other player patches (ADB in mass storage mode, home order, ...) are in mods.h. */

#define PLAYER_PATH "/usr/project/bin/player"
#define PLAYER_SIZE 8140506u
#define PLAYER_MD5_FACTORY "f52f17c351ec086b91154b490472d198"
/* every patch region zeroed (mask_patch_regions in mods.c); checked by tests/test_mods.c */
#define PLAYER_MD5_MASKED "ffc65e4c3ed21bc05fb6b490c577e054"

typedef char CsTable[CS_SLOTS][CS_SLOT_SIZE];

typedef struct {
    const char *name;      /* shown in the preset list */
    const char *languages; /* who should pick it, in plain words */
    const char *first[4];  /* encodings put on top, in order; the factory list follows */
} CsPreset;

extern const CsPreset CS_PRESETS[];
extern const int CS_PRESET_COUNT;
extern const char *const CS_FACTORY[CS_SLOTS];

/* A short, human description of an encoding name, or NULL if we have none. */
const char *cs_describe(const char *name);

/* Common encodings for the quick-pick list: name and description pairs. */
typedef struct { const char *name, *desc; } CsInfo;
extern const CsInfo CS_COMMON[];
extern const int CS_COMMON_COUNT;

void cs_factory(CsTable t);
void cs_apply_preset(CsTable t, int preset);

/* true if name is an encoding the device's libiconv accepts (and fits a slot).
 * Any other name would crash the player, so this check is mandatory. */
bool cs_name_valid(const char *name);

/* Validate all slots; on failure writes the reason and returns the bad slot index, else -1. */
int cs_validate(const CsTable t, char *why, int why_size);

/* Table <-> raw 504 bytes (unused bytes are zero). Parsing fails if a slot is not a printable name. */
void cs_to_bytes(const CsTable t, unsigned char out[CS_TABLE_BYTES]);
bool cs_from_bytes(const unsigned char in[CS_TABLE_BYTES], CsTable t);

#endif
