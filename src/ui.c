#include "ui.h"
#include "raymath.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

/* Owner's FW1.1.1 reference: theme_config.json supplies theme1 pink and the
 * secondary theme's red for destructive actions; theme1-config.ini supplies
 * list grey and dialog white. Framebuffer samples: 011/012 black, row, home,
 * value; 008 dialog; 010 pending orange; screen-current USB blue. */
const Palette ui_color = {
    .canvas = {0, 0, 0, 255}, .panel = {24, 24, 24, 255}, .well = {16, 16, 16, 255},
    .control = {41, 44, 41, 255}, .hover = {57, 56, 57, 255}, .edge = {66, 66, 66, 255},
    .ink = {255, 255, 255, 255}, .muted = {190, 190, 190, 255}, .disabled = {131, 133, 131, 255},
    .accent = {243, 1, 86, 255}, .value = {255, 0, 82, 255}, .home = {0, 250, 246, 255},
    .usb = {65, 141, 222, 255}, .dialog = {49, 56, 57, 255}, .pending = {246, 141, 0, 255},
    .danger = {246, 80, 80, 255}, .off = {190, 190, 190, 255}, .veil = {0, 0, 0, 209}
};
#define P ui_color

static const int sizes[] = {CAPTION, BODY, SECTION, TITLE};
static Font fonts[4][2];

static Font face(int size, bool bold)
{
    for (int i = 0; i < 4; i++) if (sizes[i] == size) return fonts[i][bold];
    return fonts[1][bold];
}

static bool paint, enabled;
static Rectangle clip;
static Vector2 mouse, press;

static Font load_face(const char *path, int size)
{
    int points[384], n = 0;
    for (int c = 32; c <= 126; c++) points[n++] = c;
    for (int c = 160; c <= 383; c++) points[n++] = c; /* Latin-1 and Extended-A, including double acutes */
    Font f = LoadFontEx(path, size, points, n);
    if (!f.texture.id) f = GetFontDefault();
    SetTextureFilter(f.texture, TEXTURE_FILTER_BILINEAR);
    return f;
}

void ui_init(void)
{
    for (int i = 0; i < 4; i++) {
        fonts[i][0] = load_face("C:/Windows/Fonts/segoeui.ttf", sizes[i]);
        fonts[i][1] = load_face("C:/Windows/Fonts/seguisb.ttf", sizes[i]);
    }
}

void ui_close(void)
{
    for (int i = 0; i < 4; i++) {
        for (int b = 0; b < 2; b++)
            if (fonts[i][b].texture.id != GetFontDefault().texture.id) UnloadFont(fonts[i][b]);
    }
}

void ui_frame(void)
{
    mouse = GetMousePosition();
    if (IsMouseButtonPressed(MOUSE_BUTTON_LEFT)) press = mouse;
}

void ui_pass(bool drawing, bool interactive, Rectangle input_clip)
{
    paint = drawing;
    enabled = interactive;
    clip = input_clip;
}

bool ui_painting(void) { return paint; }
bool ui_enabled(void) { return enabled && paint; }
void ui_enable(bool interactive) { enabled = interactive; }

bool ui_hover(Rectangle r)
{
    return ui_enabled() && CheckCollisionPointRec(mouse, clip) && CheckCollisionPointRec(mouse, r);
}

bool ui_click(Rectangle r)
{
    return ui_hover(r) && IsMouseButtonReleased(MOUSE_BUTTON_LEFT) &&
           CheckCollisionPointRec(press, clip) && CheckCollisionPointRec(press, r);
}

void ui_box(Rectangle r, Color fill)
{
    if (paint) DrawRectangleRounded(r, fminf(1, 2.0f*RADIUS/fminf(r.width, r.height)), 8, fill);
}

void ui_line(float x, float y, float w)
{
    if (paint) DrawRectangleRec((Rectangle){x, y, w, 1}, P.edge);
}

void ui_mark(float x, float y)
{
    if (paint) DrawCircleV((Vector2){x, y}, 3, P.pending);
}

void ui_text(const char *s, float x, float y, int size, Color color, bool bold)
{
    if (paint && y + size >= clip.y && y < clip.y + clip.height)
        DrawTextEx(face(size, bold), s, (Vector2){roundf(x), roundf(y)}, size, 0, color);
}

float ui_width(const char *s, int size, bool bold) { return MeasureTextEx(face(size, bold), s, size, 0).x; }

void ui_center(Rectangle r, const char *s, int size, Color color, bool bold)
{
    ui_text(s, r.x + (r.width-ui_width(s, size, bold))/2, r.y + (r.height-size)/2, size, color, bold);
}

/* Break at spaces when possible, and within long paths at UTF-8 codepoint boundaries. */
static float wrap(const char *s, float x, float y, float width, int size, Color color, bool bold, bool draw)
{
    Font font = face(size, bold);
    char line[1024];
    int lines = 0;
    while (*s) {
        const char *start = s, *space = NULL;
        int n = 0;
        float used = 0;
        while (*s && *s != '\n') {
            int bytes;
            int cp = GetCodepointNext(s, &bytes);
            int glyph = GetGlyphIndex(font, cp);
            float advance = font.glyphs[glyph].advanceX;
            if (!advance) advance = font.recs[glyph].width;
            advance *= (float)size/font.baseSize;
            if (n && (used + advance > width || n + bytes >= (int)sizeof line)) {
                if (*s != ' ' && space) s = space;
                break;
            }
            if (*s == ' ') space = s;
            n += bytes;
            used += advance;
            s += bytes;
        }
        n = (int)(s - start);
        memcpy(line, start, n);
        line[n] = 0;
        if (draw) ui_text(line, x, y + lines*(size+UNIT), size, color, bold);
        lines++;
        while (*s == ' ') s++;
        if (*s == '\n') s++;
    }
    return lines*(size+UNIT);
}

float ui_wrap(const char *s, float x, float y, float width, int size, Color color, bool bold)
{
    return wrap(s, x, y, width, size, color, bold, true);
}

float ui_text_height(const char *s, float width, int size, bool bold)
{
    return wrap(s, 0, 0, width, size, P.ink, bold, false);
}

Rectangle ui_row(Flow *f, float height)
{
    Rectangle r = {f->x, f->y, f->w, height};
    f->y += height + GAP;
    return r;
}

Rectangle ui_part(Rectangle row, int i, int count)
{
    float w = (row.width - (count-1)*GAP)/count;
    return (Rectangle){row.x + i*(w+GAP), row.y, w, row.height};
}

void ui_copy(Flow *f, const char *s, int size, Color color)
{
    f->y += ui_wrap(s, f->x+PAD, f->y, f->w-2*PAD, size, color, false) + GAP;
}

void ui_heading(Flow *f, Icon icon, const char *s)
{
    ui_badge(icon, f->x + PAD, f->y + 6, P.accent);
    ui_text(s, f->x + 64, f->y + GAP, SECTION, P.ink, false);
    f->y += CONTROL + UNIT;
}

void ui_badge(Icon icon, float x, float y, Color fill)
{
    if (!paint) return;
    DrawCircleV((Vector2){x+18, y+18}, 18, fill);
    ui_icon(icon, x+9, y+9, P.ink);
}

bool ui_button(Rectangle r, const char *s, ButtonStyle style)
{
    bool modal = style >= DIALOG_ACTION;
    Color ink = style == DANGER || style == DIALOG_DANGER ? P.danger : P.ink;
    Color fill = style == PRIMARY ? P.accent : P.control;
    if (ui_hover(r)) fill = style == PRIMARY ? ColorLerp(fill, P.ink, .12f) : P.hover;
    if (!modal || ui_hover(r)) ui_box(r, enabled ? fill : P.well);
    ui_center(r, s, BODY, enabled ? ink : P.disabled, style == PRIMARY || style == DIALOG_PRIMARY);
    return ui_click(r);
}

bool ui_switch(Rectangle r, bool on, float *animation)
{
    if (paint) {
        float step = fminf(1, GetFrameTime()*18);
        *animation += ((on ? 1.0f : 0.0f) - *animation)*step;
        Color track = ColorLerp(P.off, P.accent, *animation);
        if (!enabled) track = ColorLerp(P.panel, track, .42f);
        DrawRectangleRounded(r, 1, 12, track);
        float radius = r.height/2;
        DrawCircleV((Vector2){r.x + radius + (r.width-r.height)*(*animation), r.y+radius},
                    radius-3, enabled ? P.ink : P.off);
    }
    return ui_click(r);
}

/* Settings screens use separate rounded rows, with values flush right. The
 * description can wrap independently of the title and its trailing control. */
static bool setting_row(Flow *f, const char *title, const char *detail, const char *value,
                        bool on, float *animation, bool changed, bool danger)
{
    float value_width = value ? ui_width(value, BODY, false) + GAP : 0;
    float trailing = animation ? 44 : 12;
    float width = f->w - 2*PAD;
    float title_width = width - value_width - trailing - GAP;
    float text_h = ui_text_height(title, title_width, BODY, false);
    float title_h = fmaxf(24, text_h);
    float detail_h = detail && *detail ? UNIT + ui_text_height(detail, width, CAPTION, false) : 0;
    Rectangle row = {f->x, f->y, f->w, fmaxf(60, title_h + detail_h + 2*PAD)};
    f->y += row.height + UNIT;
    ui_box(row, ui_hover(row) ? P.control : P.panel);
    float x = row.x+PAD, y = row.y+(row.height-title_h-detail_h)/2;
    float right = row.x+row.width-PAD, cy = y+title_h/2;
    ui_wrap(title, x, y+(title_h-text_h)/2,
            title_width, BODY, !enabled ? P.disabled : danger ? P.danger : P.ink, false);
    if (detail_h) ui_wrap(detail, x, y+title_h+UNIT, width, CAPTION, enabled ? P.muted : P.disabled, false);
    if (value) ui_text(value, right-trailing-value_width, cy-BODY/2, BODY, enabled ? P.value : P.disabled, false);
    if (animation) ui_switch((Rectangle){right-trailing, cy-12, trailing, 24}, on, animation);
    else if (paint) {
        Color c = enabled ? P.muted : P.disabled;
        DrawLineEx((Vector2){right-8,cy-5}, (Vector2){right-3,cy}, 2, c);
        DrawLineEx((Vector2){right-3,cy}, (Vector2){right-8,cy+5}, 2, c);
    }
    if (changed) ui_mark(x-GAP, cy);
    return ui_click(row);
}

bool ui_switch_row(Flow *f, const char *title, const char *detail, const char *value,
                   bool on, float *animation, bool changed)
{
    return setting_row(f, title, detail, value, on, animation, changed, false);
}

bool ui_action_row(Flow *f, const char *title, const char *detail, const char *value, bool danger)
{
    return setting_row(f, title, detail, value, false, NULL, false, danger);
}

void ui_fit(const char *s, float x, float y, float width, int size, Color color, bool bold)
{
    if (width <= 0) return;
    if (ui_width(s, size, bold) <= width) { ui_text(s, x, y, size, color, bold); return; }
    char buf[256];
    int n = snprintf(buf, sizeof buf, "%s", s);
    if (n >= (int)sizeof buf) n = (int)sizeof buf - 1;
    while (n > 0) {
        while (n > 0 && (buf[n - 1] & 0xC0) == 0x80) n--; /* whole UTF-8 characters */
        if (n > 0) n--;
        snprintf(buf + n, sizeof buf - n, "...");
        if (ui_width(buf, size, bold) <= width) break;
    }
    ui_text(buf, x, y, size, color, bold);
}

void ui_dashes(float x, float y, float w)
{
    if (!paint) return;
    for (float i = 0; i < w; i += 8) DrawRectangleRec((Rectangle){x + i, y, fminf(4, w - i), 1}, P.edge);
}

void ui_pill(Rectangle r, const char *s, Color fill, Color ink)
{
    if (!paint) return;
    DrawRectangleRounded(r, 1, 12, fill);
    ui_center(r, s, CAPTION, ink, true);
}

static Rectangle thumb(const Scroll *s, Rectangle v, float content)
{
    float h = fmaxf(28, v.height*v.height/content);
    return (Rectangle){v.x+v.width-8, v.y+(v.height-h)*s->offset/(content-v.height), 4, h};
}

void ui_scroll(Scroll *s, Rectangle v, float content, bool input)
{
    float limit = fmaxf(0, content-v.height);
    s->offset = Clamp(s->offset, 0, limit);
    if (!input || limit == 0 || !IsMouseButtonDown(MOUSE_BUTTON_LEFT)) s->dragging = false;
    if (!input || !limit) return;
    if (CheckCollisionPointRec(mouse, v)) s->offset = Clamp(s->offset-GetMouseWheelMove()*48, 0, limit);
    Rectangle t = thumb(s, v, content);
    Rectangle rail = {v.x+v.width-14, v.y, 14, v.height};
    if (IsMouseButtonPressed(MOUSE_BUTTON_LEFT) && CheckCollisionPointRec(mouse, rail)) {
        s->dragging = true;
        s->grip = mouse.y >= t.y && mouse.y < t.y+t.height ? mouse.y-t.y : t.height/2;
    }
    if (s->dragging) s->offset = Clamp((mouse.y-v.y-s->grip)*limit/(v.height-t.height), 0, limit);
}

void ui_scrollbar(const Scroll *s, Rectangle v, float content)
{
    if (content > v.height) ui_box(thumb(s, v, content), s->dragging ? P.accent : P.edge);
}

void ui_icon(Icon icon, float x, float y, Color c)
{
    if (!paint) return;
    /* 18px line icons share the same stroke and coordinate system. */
    #define SEG(a,b,d,e) DrawLineEx((Vector2){x+(a),y+(b)}, (Vector2){x+(d),y+(e)}, 1.6f, c)
    #define BOX(a,b,w,h) DrawRectangleLinesEx((Rectangle){x+(a),y+(b),w,h}, 1.6f, c)
    switch (icon) {
    case GLYPH_PLAYER: BOX(3,0,12,18); SEG(6,14,12,14); break;
    case GLYPH_FIX: BOX(4,4,10,11); SEG(7,1,7,4); SEG(11,1,11,4);
        for (int i=6; i<=12; i+=3) { SEG(1,i,4,i); SEG(14,i,17,i); } break;
    case GLYPH_FEATURE: case GLYPH_HOME:
        for (int i=0; i<4; i++) BOX(1+9*(i%2),1+9*(i/2),7,7);
        break;
    case GLYPH_LANGUAGE:
        DrawCircleLinesV((Vector2){x+9,y+9},8,c);
        DrawEllipseLines((int)x+9,(int)y+9,4,8,c); SEG(1,9,17,9); break;
    case GLYPH_LOG: BOX(1,2,16,14); SEG(4,6,14,6); SEG(4,9,14,9); SEG(4,12,11,12); break;
    case GLYPH_CLOCK: DrawCircleLinesV((Vector2){x+9,y+9},8,c); SEG(9,4,9,9); SEG(9,9,13,11); break;
    case GLYPH_SLIDERS:
        for (int i=0; i<3; i++) { int a = 3+6*i, b = i==1 ? 12 : 6; SEG(a,1,a,17); SEG(a-2,b,a+2,b); }
        break;
    case GLYPH_FONT: SEG(1,16,7,1); SEG(7,1,13,16); SEG(4,10,10,10); SEG(12,7,18,7); SEG(15,7,15,16); break;
    }
    #undef SEG
    #undef BOX
}
