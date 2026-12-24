#ifndef M3PFIX_UI_H
#define M3PFIX_UI_H

#include "raylib.h"

/* Shared metrics for the window, cards and dialogs. */
enum { UNIT = 4, GAP = 8, PAD = 16, GUTTER = 24, RADIUS = 8, CONTROL = 48,
       CAPTION = 19, BODY = 25, SECTION = 29, TITLE = 40 };

typedef struct {
    Color canvas, panel, well, control, hover, edge;
    Color ink, muted, disabled, accent, value, home, usb, dialog, pending, danger, off, veil;
} Palette;
extern const Palette ui_color;
typedef enum { SECONDARY, PRIMARY, DANGER, DIALOG_ACTION, DIALOG_PRIMARY, DIALOG_DANGER } ButtonStyle;
typedef enum { GLYPH_PLAYER, GLYPH_FIX, GLYPH_FEATURE, GLYPH_LANGUAGE, GLYPH_LOG,
               GLYPH_CLOCK, GLYPH_SLIDERS, GLYPH_FONT, GLYPH_HOME, GLYPH_GLOBE } Icon;
typedef struct { float x, y, w; } Flow;
typedef struct { float offset, grip; bool dragging; } Scroll;

/* Load the window's fonts for a language of i18n.h (its code), with the characters of text. */
void ui_fonts(const char *code, const char *text);
/* A language's own name in its own language's font (BODY, or the given size); code is the language's code (it picks
 * the Windows font). The name is drawn on painted frames only. */
void ui_name_text(const char *code, const char *s, float x, float y, Color color);
void ui_name_text_size(const char *code, const char *s, float x, float y, int size, Color color);
float ui_name_width(const char *code, const char *s);
void ui_close(void);
void ui_frame(void);
/* Measurement calls reuse the drawing functions with paint=false and never accept input. */
void ui_pass(bool paint, bool enabled, Rectangle input_clip);
bool ui_painting(void);
bool ui_enabled(void);
void ui_enable(bool enabled);
bool ui_hover(Rectangle r);
bool ui_click(Rectangle r);
void ui_box(Rectangle r, Color fill);
void ui_line(float x, float y, float w);
void ui_mark(float x, float y);
void ui_icon(Icon icon, float x, float y, Color color);
void ui_text(const char *s, float x, float y, int size, Color color, bool bold);
float ui_width(const char *s, int size, bool bold);
void ui_center(Rectangle r, const char *s, int size, Color color, bool bold);
float ui_wrap(const char *s, float x, float y, float width, int size, Color color, bool bold);
Rectangle ui_row(Flow *f, float height);
Rectangle ui_part(Rectangle row, int i, int count);
void ui_copy(Flow *f, const char *s, int size, Color color);
float ui_text_height(const char *text, float width, int size, bool bold);
void ui_badge(Icon icon, float x, float y, Color fill);
bool ui_switch_row(Flow *f, const char *title, const char *detail, const char *value,
                   bool on, float *animation, bool changed);
bool ui_action_row(Flow *f, const char *title, const char *detail, const char *value, bool danger);
void ui_heading(Flow *f, Icon icon, const char *s);
bool ui_button(Rectangle r, const char *s, ButtonStyle style);
bool ui_switch(Rectangle r, bool on, float *animation);
/* One line, cut with "..." to the width. */
void ui_fit(const char *s, float x, float y, float width, int size, Color color, bool bold);
/* The dashed divider of the player's text viewer. */
void ui_dashes(float x, float y, float w);
/* A rounded status label. */
void ui_pill(Rectangle r, const char *s, Color fill, Color ink);
void ui_scroll(Scroll *s, Rectangle view, float content, bool input);
void ui_scrollbar(const Scroll *s, Rectangle view, float content);

#endif
