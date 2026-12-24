#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "eq.h"
#include "i18n.h"

#define RATE_OFF 0x6cba50u  /* float eq_rate[11][10] (file offset; VA 0xadba50) */
#define POINT_OFF 0x6cbc08u /* float eq_point[11][10] (VA 0xadbc08) */

const char *const EQ_KEYS[EQ_PRESETS] = {"rock", "classical", "jazz", "pop", "dance", "vocal", "metal"};
const char *const EQ_FACTORY_NAMES[EQ_PRESETS] = {N_("Rock"), N_("Classical"), N_("Jazz"), N_("Pop"), N_("Dance"),
                                                  N_("Vocal"), N_("Metal")};
const float EQ_CUSTOM_FREQ[EQ_BANDS] = {62, 250, 1000, 4000, 16000};

/* FW1.1.1's presets (rows 0-6 of eq_point / eq_rate, the odd slots) */
static const float FACTORY_FREQ[EQ_PRESETS][EQ_BANDS] = {
    {30, 100, 250, 500, 3000}, {1000, 3000, 8000, 10000, 15000}, {25, 100, 1000, 2500, 10000},
    {100, 400, 1000, 5000, 10000}, {200, 500, 1000, 4000, 10000}, {50, 250, 1000, 3000, 8000},
    {100, 250, 1000, 4000, 15000}};
static const float FACTORY_GAIN[EQ_PRESETS][EQ_BANDS] = {
    {-2, -8, 2, -8, -1}, {-3, -6, -6, -4, -4}, {-4, -4, 0, -3, -1}, {-3, -7, -7, -3, -1},
    {-6, -6, -8, -8, -5}, {-6, 0, -6, -8, -13}, {-5, -5, -4, 0, -6}};

void eq_factory(EqSet *e)
{
    memset(e, 0, sizeof *e);
    for (int p = 0; p < EQ_PRESETS; p++) {
        memcpy(e->preset[p].freq, FACTORY_FREQ[p], sizeof e->preset[p].freq);
        memcpy(e->preset[p].gain, FACTORY_GAIN[p], sizeof e->preset[p].gain);
        snprintf(e->preset[p].key, sizeof e->preset[p].key, "%s", EQ_KEYS[p]);
    }
}

bool eq_curves_equal(const EqSet *a, const EqSet *b)
{
    for (int p = 0; p < EQ_PRESETS; p++)
        for (int k = 0; k < EQ_BANDS; k++)
            if (a->preset[p].freq[k] != b->preset[p].freq[k] || a->preset[p].gain[k] != b->preset[p].gain[k]) return false;
    return true;
}

bool eq_names_equal(const EqSet *a, const EqSet *b)
{
    for (int p = 0; p < EQ_PRESETS; p++)
        if (strcmp(a->preset[p].key, b->preset[p].key) || strcmp(a->preset[p].name, b->preset[p].name)) return false;
    return true;
}

bool eq_names_factory(const EqSet *e)
{
    for (int p = 0; p < EQ_PRESETS; p++)
        if (strcmp(e->preset[p].key, EQ_KEYS[p]) || e->preset[p].name[0]) return false;
    return true;
}

bool eq_customs_equal(const EqSet *a, const EqSet *b)
{
    return memcmp(a->custom, b->custom, sizeof a->custom) == 0;
}

bool eq_is_factory(const EqSet *e)
{
    EqSet f;
    eq_factory(&f);
    return eq_curves_equal(e, &f) && eq_names_factory(e) && eq_customs_equal(e, &f);
}

bool eq_name_valid(const char *name)
{
    size_t n = strlen(name);
    if (n >= EQ_NAME) return false;
    for (const unsigned char *s = (const unsigned char *)name; *s; s++)
        if (*s < 32 || strchr("\"|\\&'$`", *s) || *s == 127) return false;
    return true;
}

bool eq_valid(const EqSet *e, char *why, int why_size)
{
    for (int p = 0; p < EQ_PRESETS; p++) {
        const EqPreset *q = &e->preset[p];
        bool known = false;
        for (int k = 0; k < EQ_PRESETS; k++)
            if (!strcmp(q->key, EQ_KEYS[k])) known = true;
        if (!known) { snprintf(why, why_size, "EQ preset %d: unknown key '%s'", p + 1, q->key); return false; }
        for (int k = 0; k < p; k++)
            if (!strcmp(q->key, e->preset[k].key)) { snprintf(why, why_size, "EQ preset %d is in the list twice", p + 1); return false; }
        if (!eq_name_valid(q->name)) { snprintf(why, why_size, "EQ preset %d: the name is too long or has one of \" | \\ & ' $ `", p + 1); return false; }
        for (int b = 0; b < EQ_BANDS; b++) {
            if (!(q->freq[b] >= EQ_FREQ_MIN && q->freq[b] <= EQ_FREQ_MAX)) { snprintf(why, why_size, "EQ preset %d: a frequency is out of range", p + 1); return false; }
            if (!(q->gain[b] >= EQ_GAIN_MIN && q->gain[b] <= EQ_GAIN_MAX)) { snprintf(why, why_size, "EQ preset %d: a gain is out of range", p + 1); return false; }
        }
    }
    for (int c = 0; c < EQ_CUSTOMS; c++)
        for (int b = 0; b < EQ_BANDS; b++)
            if (!(e->custom[c][b] >= EQ_CUSTOM_MIN && e->custom[c][b] <= EQ_GAIN_MAX)) { snprintf(why, why_size, "Custom %d: a gain is out of range", c + 1); return false; }
    return true;
}

static float rdf(const unsigned char *p) { float f; memcpy(&f, p, 4); return f; }
static void wrf(unsigned char *p, float f) { memcpy(p, &f, 4); }

void eq_read(const unsigned char *img, EqSet *e)
{
    for (int p = 0; p < EQ_PRESETS; p++)
        for (int b = 0; b < EQ_BANDS; b++) {
            e->preset[p].freq[b] = rdf(img + POINT_OFF + 40u * p + 4u * (2 * b + 1));
            e->preset[p].gain[b] = rdf(img + RATE_OFF + 40u * p + 4u * (2 * b + 1));
        }
}

void eq_write(unsigned char *img, const EqSet *e)
{
    for (int p = 0; p < EQ_PRESETS; p++)
        for (int b = 0; b < EQ_BANDS; b++) {
            wrf(img + POINT_OFF + 40u * p + 4u * (2 * b + 1), e->preset[p].freq[b]);
            wrf(img + RATE_OFF + 40u * p + 4u * (2 * b + 1), e->preset[p].gain[b]);
        }
}

void eq_mask(unsigned char *img)
{
    for (int p = 0; p < EQ_PRESETS; p++)
        for (int b = 0; b < EQ_BANDS; b++) {
            memset(img + POINT_OFF + 40u * p + 4u * (2 * b + 1), 0, 4);
            memset(img + RATE_OFF + 40u * p + 4u * (2 * b + 1), 0, 4);
        }
}

void eq_custom_bytes(const EqSet *e, int c, unsigned char out[40])
{
    memset(out, 0, 40);
    for (int b = 0; b < EQ_BANDS; b++) wrf(out + 4 * (2 * b + 1), e->custom[c][b]);
}

void eq_custom_from_bytes(EqSet *e, int c, const unsigned char *in, int len)
{
    for (int b = 0; b < EQ_BANDS; b++) {
        float g = len >= 40 ? rdf(in + 4 * (2 * b + 1)) : 0;
        e->custom[c][b] = isfinite(g) && g >= EQ_CUSTOM_MIN && g <= EQ_GAIN_MAX ? g : 0;
    }
}

/* ---- files: one EQ item each ---- */

bool eq_item_save(const EqItem *it, const char *path, char *err, int err_size)
{
    FILE *f = fopen(path, "w");
    if (!f) { snprintf(err, err_size, "cannot write %s", path); return false; }
    fprintf(f, "# m3pfix EQ curve for the FiiO M3 Pro (FW1.1.1): five bands, <Hz>:<dB>. 'Load' puts it into the selected\n"
               "# preset or custom slot. key: the factory preset it is (its name in every language), name: an own name.\n");
    fprintf(f, "key=%s\nname=%s\nbands=", it->key, it->name);
    for (int b = 0; b < EQ_BANDS; b++) fprintf(f, "%s%g:%g", b ? "," : "", it->freq[b], it->gain[b]);
    fprintf(f, "\n");
    bool ok = fclose(f) == 0;
    if (!ok) snprintf(err, err_size, "error writing %s", path);
    return ok;
}

bool eq_item_load(EqItem *it, const char *path, char *err, int err_size)
{
    FILE *f = fopen(path, "r");
    if (!f) { snprintf(err, err_size, "cannot open %s", path); return false; }
    EqItem n;
    memset(&n, 0, sizeof n);
    bool bands = false, ok = true;
    char line[512];
    while (ok && fgets(line, sizeof line, f)) {
        line[strcspn(line, "\r\n")] = 0;
        if (!line[0] || line[0] == '#') continue;
        if (!strncmp(line, "key=", 4)) {
            if (strlen(line + 4) >= sizeof n.key) ok = false;
            else snprintf(n.key, sizeof n.key, "%.11s", line + 4);
        } else if (!strncmp(line, "name=", 5)) {
            if (strlen(line + 5) >= sizeof n.name || !eq_name_valid(line + 5)) ok = false;
            else snprintf(n.name, sizeof n.name, "%.31s", line + 5);
        } else if (!strncmp(line, "bands=", 6)) {
            char *s = line + 6;
            for (int b = 0; b < EQ_BANDS && ok; b++) {
                char *end;
                n.freq[b] = strtof(s, &end);
                if (*end != ':') { ok = false; break; }
                n.gain[b] = strtof(end + 1, &end);
                if (*end != (b < EQ_BANDS - 1 ? ',' : 0)) { ok = false; break; }
                s = end + 1;
                if (!(n.freq[b] >= EQ_FREQ_MIN && n.freq[b] <= EQ_FREQ_MAX) || !(n.gain[b] >= EQ_GAIN_MIN && n.gain[b] <= EQ_GAIN_MAX))
                    ok = false;
            }
            bands = ok;
        } else ok = false;
    }
    fclose(f);
    if (ok && n.key[0]) {
        bool known = false;
        for (int k = 0; k < EQ_PRESETS; k++) known |= !strcmp(n.key, EQ_KEYS[k]);
        ok = known;
    }
    if (!ok || !bands) { snprintf(err, err_size, "%s is not a valid EQ curve", path); return false; }
    *it = n;
    return true;
}

/* ---- the curve ---- */

float eq_response(const float *freq, const float *gain, int n, float f)
{
    const double fs = 48000, q = 1.5, pi = 3.14159265358979;
    double total = 0;
    for (int k = 0; k < n; k++) {
        if (fabs(gain[k]) <= 0.01 || freq[k] <= 0 || freq[k] >= fs / 2) continue;
        /* RBJ peaking biquad, as the player (wzSetFilterParas) */
        double A = sqrt(pow(10, gain[k] / 20)), w0 = 2 * pi * freq[k] / fs, alpha = sin(w0) / (2 * q);
        double b0 = 1 + alpha * A, b1 = -2 * cos(w0), b2 = 1 - alpha * A;
        double a0 = 1 + alpha / A, a1 = -2 * cos(w0), a2 = 1 - alpha / A;
        double w = 2 * pi * f / fs;
        double cr = cos(w), ci = -sin(w), c2r = cos(2 * w), c2i = -sin(2 * w);
        double nr = b0 + b1 * cr + b2 * c2r, ni = b1 * ci + b2 * c2i;
        double dr = a0 + a1 * cr + a2 * c2r, di = a1 * ci + a2 * c2i;
        total += 10 * log10((nr * nr + ni * ni) / (dr * dr + di * di));
    }
    return (float)total;
}
