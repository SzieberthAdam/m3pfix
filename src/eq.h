#ifndef M3PFIX_EQ_H
#define M3PFIX_EQ_H

#include <stdbool.h>

/* F4: the player's EQ slots (research/investigations/B3.md, "Where the EQ lives").
 *
 * The EQ menu lists OFF, seven presets and Custom 1-3. A preset is a row of two float tables in the player program,
 * eq_rate (gains, file offset 0x6cba50) and eq_point (centre frequencies, 0x6cbc08), 10 floats a row of which only
 * the odd ones are used: five peaking bands (Q 1.5) of any frequency and gain. Rows 0-6 are the presets in menu order;
 * the menu labels them with the eq texts "rock", "classical", "jazz", "pop", "dance", "vocal", "metal" of the current
 * language. Custom 1-3 are the files /eq_custom_1.txt ... _3.txt (10 float32 in the same layout, at 62, 250, 1k, 4k and
 * 16k Hz, +-12 dB), which the player's own editor writes.
 *
 * m3pfix edits the presets (their curves go into the program with "Write to player"), their order and their names
 * (a name goes into the eq texts of every language folder of the player, language.h), and the custom curves. A preset
 * moved to another row keeps its name in every language: it carries the key of the factory preset it came from. */

enum { EQ_PRESETS = 7, EQ_CUSTOMS = 3, EQ_BANDS = 5, EQ_NAME = 32 };

typedef struct {
    float freq[EQ_BANDS];   /* Hz */
    float gain[EQ_BANDS];   /* dB */
    char key[12];           /* the factory preset whose translated name it shows ("rock" ...), unless name is set */
    char name[EQ_NAME];     /* its own name, the same in every language; "" = the translated name of key */
} EqPreset;

typedef struct {
    EqPreset preset[EQ_PRESETS];
    float custom[EQ_CUSTOMS][EQ_BANDS]; /* dB at EQ_CUSTOM_FREQ */
} EqSet;

extern const char *const EQ_KEYS[EQ_PRESETS];       /* the factory row order: rock, classical, ... */
extern const char *const EQ_FACTORY_NAMES[EQ_PRESETS]; /* their English names */
extern const float EQ_CUSTOM_FREQ[EQ_BANDS];
/* presets: -15 .. +12 dB (FiiO's Vocal cuts 13 dB); Custom: -12 .. +12 dB, as the player's own editor */
enum { EQ_FREQ_MIN = 20, EQ_FREQ_MAX = 20000, EQ_GAIN_MIN = -15, EQ_GAIN_MAX = 12, EQ_CUSTOM_MIN = -12 };

void eq_factory(EqSet *e);
bool eq_is_factory(const EqSet *e);
/* curves and order (the program part) */
bool eq_curves_equal(const EqSet *a, const EqSet *b);
/* names and their keys (the language-file part) */
bool eq_names_equal(const EqSet *a, const EqSet *b);
bool eq_names_factory(const EqSet *e);
bool eq_customs_equal(const EqSet *a, const EqSet *b);
/* A name may hold any letters but none of " | \ & ' $ ` and no control character (the player's text files and the
 * shell that writes them). */
bool eq_name_valid(const char *name);
bool eq_valid(const EqSet *e, char *why, int why_size);

/* The program part: read the presets' curves from a player image (keys and names stay), write them into one. */
void eq_read(const unsigned char *img, EqSet *e);
void eq_write(unsigned char *img, const EqSet *e);
/* The program bytes the presets use (masked for the FW1.1.1 check, mods.c). */
void eq_mask(unsigned char *img);

/* The custom files: 40 bytes each. */
void eq_custom_bytes(const EqSet *e, int c, unsigned char out[40]);
void eq_custom_from_bytes(EqSet *e, int c, const unsigned char *in, int len);

/* One EQ item (a preset or a custom curve) in a text file (m3pfix-data\eq\*.txt). key: the factory preset it is
 * ("" for none), name: an own name ("" for none). Load changes it only if the whole file is valid. */
typedef struct {
    char key[12];
    char name[EQ_NAME];
    float freq[EQ_BANDS], gain[EQ_BANDS];
} EqItem;
bool eq_item_save(const EqItem *it, const char *path, char *err, int err_size);
bool eq_item_load(EqItem *it, const char *path, char *err, int err_size);

/* The response in dB of a set of peaking bands (Q 1.5) at frequency f, at a 48 kHz sample rate. */
float eq_response(const float *freq, const float *gain, int n, float f);

#endif
