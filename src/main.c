/* m3pfix desktop UI. Jobs, validation and device snapshots belong to the existing core. */
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "ui.h"
#include "backup.h"
#include "filedlg.h"
#include "firmware.h"
#include "font.h"
#include "language.h"
#include "settings.h"
#include "worker.h"

#define P ui_color

typedef enum { PLAYER, MAINTENANCE, PRESETS, FIXES, FEATURES, LANGUAGE, LOG, PAGE_COUNT } Page;
typedef enum { NONE, WRITE, RESTART, ADB, INSTALL, RESTORE, SET_LANGUAGE } Dialog;
typedef enum { CODE_IDLE, CODE_POOL, CODE_ORDER } CodeSource;
typedef struct {
    CodeSource source;
    int index;
    Vector2 start;
    bool moved;
} CodeDrag;

typedef struct {
    PlayerState device;
    PatchWanted edit;
    FontInfo font;
    Page page;
    Dialog dialog;
    bool backup, busy, present, reading, backup_later, want_write;
    bool backup_shown;   /* the backup panel is up: during a backup, and after it until OK */
    double backup_t0;    /* when the shown backup started */
    bool menu_open;
    Scroll scroll[PAGE_COUNT], menu_scroll, pool_scroll;
    Rectangle measured_pool; /* page coordinates, before the workspace scroll is applied */
    CodeDrag code_drag;
    int selected, preset, drag;
    int language;      /* the menu language picked on the Language page (a value of language.h), -1 = none */
    int log_seen;      /* log lines when the Log page last scrolled to its end */
    float switches[MOD_COUNT], adb_switch;
    char settings_path[600], settings_note[1400];
} Window;

/* The switches in the order of how much they matter to most owners: freezes and hangs first. N2 (ADB in file
 * transfer mode) is on the Maintenance page. */
static const int FIX_ORDER[] = {MOD_AUTOSAVE, MOD_SCANWAIT, MOD_RESUME, MOD_SEEKWAIT, MOD_UTF8, MOD_SKIPLIMIT, MOD_SDMOUNT,
                                MOD_GAPLESS, MOD_EQGAIN, MOD_BOTTOMTAP, MOD_LOCKSCREEN, MOD_LOGFLUSH, MOD_COVERNOTE, MOD_FOLDERPIC, MOD_CLOCKKEEP};
static const int FEATURE_ORDER[] = {MOD_CUEMULTI, MOD_CUEFOLDER, MOD_CUETRACKNO, MOD_REPLAYGAIN, MOD_BITRATE, MOD_NODELETE, MOD_SCANCANCEL, MOD_LETTERBAR, MOD_BARMARKS, MOD_FOLDERLET, MOD_LISTPAD,
                                    MOD_TOUCHWAKE, MOD_NOHOMESWIPE};
_Static_assert(sizeof FIX_ORDER / sizeof FIX_ORDER[0] + sizeof FEATURE_ORDER / sizeof FEATURE_ORDER[0] + 1 == MOD_COUNT,
               "every mod must be on a page");

static const struct { const char *name; Icon icon; } pages[PAGE_COUNT] = {
    [PLAYER] = {"Player", GLYPH_PLAYER}, [MAINTENANCE] = {"Maintenance", GLYPH_CLOCK},
    [PRESETS] = {"Presets", GLYPH_SLIDERS}, [FIXES] = {"Bug fixes", GLYPH_FIX},
    [FEATURES] = {"Features", GLYPH_FEATURE}, [LANGUAGE] = {"Language", GLYPH_LANGUAGE},
    [LOG] = {"Log", GLYPH_LOG}
};

static void factory(PatchWanted *w)
{
    cs_factory(w->table);
    memset(w->mod_on, 0, sizeof w->mod_on);
    home_factory(w->home_order);
    touch_factory(w->touch);
}

static bool pending(const Window *a)
{
    const PlayerState *s = &a->device;
    const PatchWanted *w = &a->edit;
    CsTable stock;
    cs_factory(stock);
    return s->firmware_ok &&
           (memcmp(w->table, s->device_table, sizeof w->table) ||
            s->code_patched == (memcmp(w->table, stock, sizeof stock) == 0) ||
            memcmp(w->mod_on, s->mod_on, sizeof w->mod_on) ||
            memcmp(w->home_order, s->home_order, sizeof w->home_order) ||
            memcmp(w->touch, s->touch, sizeof w->touch));
}

static void request_write(Window *a)
{
    char why[256];
    if (!a->backup) worker_log("Make a full backup first.");
    else if (!a->device.firmware_ok) worker_log("Read the player first.");
    else if (cs_validate(a->edit.table, why, sizeof why) >= 0) worker_log(why);
    else if (!pending(a)) worker_log("The player already has these settings.");
    else a->dialog = WRITE;
}

static void read_player(Window *a)
{
    if (worker_start(JOB_CONNECT, NULL)) a->reading = true;
}

static void update_player(Window *a)
{
    static double next_check;
    bool snapshot = worker_take_state(&a->device);
    if (snapshot && a->device.firmware_ok) pp_wanted_from_state(&a->device, &a->edit);
    if (snapshot) {
        a->language = -1; /* the language list starts again from what the player has */
        a->code_drag.source = CODE_IDLE;
        a->reading = false;
    }
    if (snapshot || IsMouseButtonPressed(MOUSE_BUTTON_LEFT) || IsMouseButtonReleased(MOUSE_BUTTON_LEFT) ||
        IsFileDropped() || GetTime() >= next_check) {
        a->backup = backup_exists(NULL, 0);
        next_check = GetTime() + 1;
    }
    bool present = worker_present();
    if (present && !a->present && !worker_busy()) read_player(a);
    if (!present && a->present && !worker_busy()) {
        a->device.connected = a->device.firmware_ok = false;
        a->dialog = NONE;
        worker_log("Player disconnected.");
    }
    a->present = present;
    a->busy = worker_busy();
    if (!a->busy) a->reading = false;
    if (!a->backup) a->page = PLAYER;
    if (!a->backup || a->busy) {
        a->dialog = NONE;
        a->menu_open = false;
        a->drag = -1;
        a->code_drag.source = CODE_IDLE;
    }
    if (a->want_write) {
        a->want_write = false;
        if (!a->busy) request_write(a);
    }
}

static void drops(Window *a)
{
    if (!IsFileDropped()) return;
    FilePathList files = LoadDroppedFiles();
    if (!a->backup) worker_log("Dropped file ignored: make a full backup first.");
    else if (a->busy || a->dialog != NONE) worker_log("Dropped file ignored: finish the current operation first.");
    else for (unsigned i = 0; i < files.count; i++) {
        const char *file = files.paths[i];
        if (IsFileExtension(file, ".zip")) fw_store_zip(file, worker_log);
        else if (IsFileExtension(file, ".ttf;.otf")) {
            if (font_stage(file, &a->font, worker_log)) {
                if (a->device.connected) a->dialog = INSTALL;
                else worker_log("Font checked; read the player to install it (drop it again then).");
            }
        } else worker_log("Dropped file ignored: drop a .ttf/.otf font, or FiiO's M3Pro.zip (FW1.1.1).");
    }
    UnloadDroppedFiles(files);
}

/* Original line drawing in the blue of the player's USB connection screen. */
static void usb_art(Rectangle r, bool connected)
{
    if (!ui_painting()) return;
    float x = r.x, y = r.y, k = r.width/96;
    Rectangle monitor = {x, y+5*k, 60*k, 40*k};
    Rectangle player = {x+74*k, y, 20*k, 48*k};
    DrawRectangleRoundedLinesEx(monitor, .14f, 6, 2, P.usb);
    DrawRectangleRoundedLinesEx(player, .16f, 6, 2, P.usb);
    DrawLineEx((Vector2){x+30*k,y+46*k}, (Vector2){x+30*k,y+53*k}, 2, P.usb);
    DrawLineEx((Vector2){x+19*k,y+53*k}, (Vector2){x+41*k,y+53*k}, 2, P.usb);
    DrawLineEx((Vector2){x+78*k,y+40*k}, (Vector2){x+90*k,y+40*k}, 1, P.usb);
    if (connected) {
        DrawLineEx((Vector2){x+61*k,y+30*k}, (Vector2){x+67*k,y+30*k}, 2, P.usb);
        DrawLineEx((Vector2){x+67*k,y+30*k}, (Vector2){x+67*k,y+55*k}, 2, P.usb);
        DrawLineEx((Vector2){x+67*k,y+55*k}, (Vector2){x+84*k,y+55*k}, 2, P.usb);
        DrawLineEx((Vector2){x+84*k,y+55*k}, (Vector2){x+84*k,y+49*k}, 2, P.usb);
    }
}

static void connection(Window *a, Flow *f)
{
    bool unlocked = ui_enabled();
    ui_enable(!a->busy && a->dialog == NONE);
    ui_heading(f, GLYPH_PLAYER, "USB connection");
    Rectangle model = ui_row(f, 80);
    ui_box(model, P.panel);
    ui_text("FiiO M3 Pro", model.x+PAD, model.y+GAP, SECTION, P.ink, false);
    const char *state = !a->device.connected ? "Connect by USB with ADB enabled."
                      : !a->device.firmware_ok ? "Unsupported firmware"
                      : a->device.table_factory ? "FW1.1.1  /  Factory code pages" : "FW1.1.1  /  Modified code pages";
    ui_wrap(state, model.x+PAD, model.y+40, model.width-116, CAPTION,
            a->device.connected && !a->device.firmware_ok ? P.danger : P.muted, false);
    usb_art((Rectangle){model.x+model.width-88, model.y+19, 72, 42}, a->device.connected);
    Rectangle buttons = ui_row(f, CONTROL);
    if (ui_button(ui_part(buttons, 0, 2), "Read player", PRIMARY)) read_player(a);
    if (ui_button(ui_part(buttons, 1, 2), "Full backup (zip)", SECONDARY)) worker_start(JOB_BACKUP, NULL);
    ui_enable(unlocked);
    ui_copy(f, a->backup ? "Full backup and player copies are in m3pfix-data\\backups."
                        : "Full backup required: press \"Full backup (zip)\". Until it exists, m3pfix changes nothing on the "
                          "player and the other controls stay locked.",
            CAPTION, a->backup ? P.muted : P.pending);
    if (a->device.connected && !a->device.firmware_ok) {
        if (ui_button(ui_row(f, CONTROL), "Copy FW1.1.1 update to SD card", SECONDARY)) worker_start(JOB_COPY_FW, NULL);
        ui_copy(f, "Drop FiiO's M3Pro.zip here, then copy the update and install it on the player.", CAPTION, P.muted);
    }
}

/* Without a connection the Player page shows only what to do on the player. */
static void connect_help(Window *a, Flow *f)
{
    static const char *const STEPS[] = {
        "Connect the player to this PC with a USB data cable and switch it on.",
        "On the player open Settings, then System settings.",
        "Scroll to the end of the list and open About M3 Pro (the last row).",
        "Tap the 3rd row - the SD card size, right under the firmware version (FW1.1.1) - 10 times quickly, "
        "less than half a second apart.",
        "The player shows ADB MODE. m3pfix then finds and reads the player by itself.",
    };
    ui_heading(f, GLYPH_PLAYER, a->present ? "Player found, reading..." : "Connect the player");
    for (int i = 0; i < (int)(sizeof STEPS / sizeof STEPS[0]); i++) {
        char num[8];
        snprintf(num, sizeof num, "%d", i + 1);
        float x = f->x + PAD, w = f->w - 2*PAD - 40;
        float h = ui_text_height(STEPS[i], w, BODY, false);
        if (ui_painting()) {
            DrawCircleV((Vector2){x + 14, f->y + 14}, 14, P.accent);
            ui_center((Rectangle){x, f->y, 28, 28}, num, CAPTION, P.ink, true);
        }
        ui_wrap(STEPS[i], x + 40, f->y + 1, w, BODY, P.ink, false);
        f->y += fmaxf(28, h) + GAP + UNIT;
    }
    ui_copy(f, "ADB switched on this way stays on until the player restarts. With Permanent ADB (Maintenance page) "
               "it is on after every start, and steps 2 to 4 are not needed.", CAPTION, P.muted);
    if (!a->backup)
        ui_copy(f, "The first time, m3pfix asks you to make a full backup of the player before anything else; it takes about "
                   "a minute and a half.", CAPTION, P.pending);
    bool unlocked = ui_enabled();
    ui_enable(!a->busy && a->dialog == NONE);
    if (ui_button(ui_row(f, CONTROL), "Read player", SECONDARY)) read_player(a);
    ui_enable(unlocked);
}

static void maintenance(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_CLOCK, "System settings");
    bool allowed = ui_enabled();
    ui_enable(allowed && a->device.connected);
    char adb_detail[200] = "Keep USB debugging available after a restart.";
    if (a->device.connected && a->device.adb_permanent)
        snprintf(adb_detail, sizeof adb_detail, "%s Boot script MD5: %s%s.",
                 a->device.adb_outdated ? "On, with a different boot script: switch it off and on to replace it."
                                        : "Keep USB debugging available after a restart.",
                 a->device.adb_md5[0] ? a->device.adb_md5 : "unknown",
                 a->device.adb_outdated ? " (different)" : " (current)");
    if (ui_switch_row(f, "Permanent ADB", adb_detail, NULL,
                      a->device.adb_permanent, &a->adb_switch, false))
        a->dialog = ADB;
    ui_enable(allowed);
    {
        int m = MOD_ADB_MS;
        bool changed = a->device.firmware_ok && a->edit.mod_on[m] != a->device.mod_on[m];
        if (ui_switch_row(f, MODS[m].title, "File transfer (mass storage) keeps ADB on, so m3pfix reaches the player "
                          "in that mode too. Takes effect with 'Write to player'.",
                          NULL, a->edit.mod_on[m], &a->switches[m], changed))
            a->edit.mod_on[m] = !a->edit.mod_on[m];
    }
    ui_enable(allowed && a->device.connected);
    time_t now = time(NULL);
    struct tm *local = localtime(&now);
    char pc_time[8] = "";
    if (local) strftime(pc_time, sizeof pc_time, "%H:%M", local);
    char detail[120] = "Use this computer's local date and time.";
    if (a->device.connected && a->device.clock_known) {
        /* the player's wall clock is UTC (no time zone on the device); it runs on from the moment it was read */
        time_t dev = (time_t)(a->device.clock_epoch + ((long long)now - a->device.clock_read_at));
        struct tm *d = gmtime(&dev);
        char dt[24] = "";
        if (d) strftime(dt, sizeof dt, "%Y-%m-%d %H:%M", d);
        snprintf(detail, sizeof detail, "Use this computer's local date and time. The M3 Pro's clock: %s.", dt);
    }
    if (ui_action_row(f, "Set clock from PC", detail, pc_time, false))
        worker_start(JOB_SET_CLOCK, NULL);
    ui_enable(allowed);
    if (ui_action_row(f, "Restart player", NULL, NULL, true)) {
        if (a->device.connected) a->dialog = RESTART;
        else worker_log("Read the player first.");
    }
}

/* Save or load through the Windows file dialog; the card then says which file it was. */
static void settings_file(Window *a, bool save)
{
    char path[600], err[300], msg[1100];
    if (!a->settings_path[0]) settings_default_path(a->settings_path, sizeof a->settings_path);
    snprintf(path, sizeof path, "%s", a->settings_path);
    if (!file_dialog(save, path, sizeof path)) return;
    const char *name = strrchr(path, '\\') ? strrchr(path, '\\') + 1 : path;
    char folder[600];
    snprintf(folder, sizeof folder, "%.*s", (int)(name - path - (name > path)), path);
    PatchWanted w = a->edit;
    if (save && settings_save(&w, path, err, sizeof err)) {
        snprintf(a->settings_note, sizeof a->settings_note, "Saved as %s in %s", name, folder);
        snprintf(msg, sizeof msg, "Settings saved to %s.", path);
    } else if (!save && settings_load(&w, path, err, sizeof err)) {
        a->edit = w;
        snprintf(a->settings_note, sizeof a->settings_note, "Loaded %s from %s. Press 'Write to player' to use it.",
                 name, folder);
        snprintf(msg, sizeof msg, "Settings loaded from %s; nothing written yet.", path);
    } else {
        snprintf(a->settings_note, sizeof a->settings_note, "%s failed: %s", save ? "Saving" : "Loading", err);
        snprintf(msg, sizeof msg, "ERROR: %s", err);
    }
    snprintf(a->settings_path, sizeof a->settings_path, "%s", path);
    worker_log(msg);
}

static void presets(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_SLIDERS, "Built-in presets");
    if (ui_action_row(f, "Bug fixes only", "Switch on the bug fixes.", NULL, false))
        for (int i=0; i<MOD_COUNT; i++) a->edit.mod_on[i] = !MODS[i].feature;
    if (ui_action_row(f, "Recommended", "Switch on all changes recommended for the player.", NULL, false))
        for (int i=0; i<MOD_COUNT; i++) a->edit.mod_on[i] = !MODS[i].optional;
    if (ui_action_row(f, "Factory reset (everything)",
                      "Reset fixes, features, touch limits, home order and code pages, then review the write. Permanent ADB is kept.",
                      NULL, true)) {
        factory(&a->edit);
        a->want_write = true;
    }
}

static void saved(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_SLIDERS, "My settings");
    ui_copy(f, "Code pages, switches, touch limits and home order in a small text file. After loading, "
               "'Write to player' puts them on the player.", CAPTION, P.muted);
    Rectangle row = ui_row(f, CONTROL);
    if (ui_button(ui_part(row, 0, 2), "Save as...", SECONDARY)) settings_file(a, true);
    if (ui_button(ui_part(row, 1, 2), "Load...", SECONDARY)) settings_file(a, false);
    if (a->settings_note[0])
        ui_copy(f, a->settings_note, CAPTION, strstr(a->settings_note, "failed") ? P.danger : P.home);
}

/* Plain lines with dashed dividers, like the player's text viewer; oldest first. */
static void logs(Flow *f, int limit)
{
    int n = worker_log_count(), start = n > limit ? n-limit : 0;
    float width = f->w-2*PAD;
    ui_dashes(f->x+PAD, f->y, width);
    f->y += GAP;
    for (int i=start; i<n; i++) {
        char line[300];
        worker_log_line(i, line, sizeof line);
        Color ink = !strncmp(line,"ERROR",5) || !strncmp(line,"WARNING",7) ? P.danger : P.ink;
        f->y += ui_wrap(line, f->x+PAD, f->y, width, CAPTION, ink, false);
        ui_dashes(f->x+PAD, f->y+UNIT, width);
        f->y += GAP+UNIT;
    }
}

static void activity(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_LOG, a->page == LOG ? "Activity log" : "Latest activity");
    logs(f, a->page == LOG ? worker_log_count() : 3);
}

static void mods(Window *a, Flow *f)
{
    bool feature = a->page == FEATURES;
    ui_heading(f, feature ? GLYPH_FEATURE : GLYPH_FIX, feature ? "Feature switches" : "Bug fix switches");
    const int *order = feature ? FEATURE_ORDER : FIX_ORDER;
    int count = feature ? (int)(sizeof FEATURE_ORDER / sizeof *FEATURE_ORDER) : (int)(sizeof FIX_ORDER / sizeof *FIX_ORDER);
    for (int k = 0; k < count; k++) {
        int i = order[k];
        const Mod *m = &MODS[i];
        char detail[512];
        snprintf(detail, sizeof detail, "%s%s", m->optional ? "Optional, not recommended. " : "", m->desc);
        bool changed = a->device.firmware_ok && a->edit.mod_on[i] != a->device.mod_on[i];
        if (ui_switch_row(f, m->title, detail, NULL, a->edit.mod_on[i], &a->switches[i], changed))
            a->edit.mod_on[i] = !a->edit.mod_on[i];
    }
}

static void touch_limits(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_SLIDERS, "Touch limits");
    for (int i=0; i<TOUCH_COUNT; i++) {
        char desc[200], value[24];
        snprintf(desc, sizeof desc, "%s Factory %d%s%s.", TOUCH[i].desc, TOUCH[i].factory, *TOUCH[i].unit ? " " : "",
                 TOUCH[i].unit);
        float width = f->w-2*PAD, stepper = 2*CONTROL+56;
        float title_width = width-stepper-GAP;
        float title_h = ui_text_height(TOUCH[i].title, title_width, BODY, false);
        float upper_h = fmaxf(CONTROL, title_h);
        float height = 2*PAD+upper_h+GAP+ui_text_height(desc,width,CAPTION,false);
        Rectangle row = {f->x, f->y, f->w, height};
        ui_box(row, P.panel);
        float x = row.x+PAD, y = row.y+PAD, right = x+width;
        ui_wrap(TOUCH[i].title, x, y+(upper_h-title_h)/2, title_width, BODY, P.ink, false);
        if (a->device.firmware_ok && a->edit.touch[i] != a->device.touch[i])
            ui_mark(x-GAP, y+upper_h/2);
        float sy = y+(upper_h-CONTROL)/2;
        if (ui_button((Rectangle){right-stepper,sy,CONTROL,CONTROL}, "-", SECONDARY) && a->edit.touch[i]>TOUCH[i].min)
            a->edit.touch[i]--;
        snprintf(value, sizeof value, "%d%s%s", a->edit.touch[i], *TOUCH[i].unit ? " " : "", TOUCH[i].unit);
        ui_center((Rectangle){right-CONTROL-56,sy,56,CONTROL}, value, BODY, P.value, false);
        if (ui_button((Rectangle){right-CONTROL,sy,CONTROL,CONTROL}, "+", SECONDARY) && a->edit.touch[i]<TOUCH[i].max)
            a->edit.touch[i]++;
        ui_wrap(desc, x, y+upper_h+GAP, width, CAPTION, P.muted, false);
        f->y += height+UNIT;
    }
    if (ui_button(ui_row(f, CONTROL), "Factory values", SECONDARY)) touch_factory(a->edit.touch);
}

static void player_font(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_FONT, "Player font");
    const char *now = !a->device.connected ? "Read the player to see its font."
                    : !a->device.font_custom ? "Factory font (Microsoft YaHei, all languages)."
                    : a->device.font_trial ? "Custom font on trial, confirmed after a minute of use." : "Custom font installed.";
    ui_copy(f, now, BODY, P.ink);
    ui_copy(f, "Drop a .ttf or .otf file onto the window to use it for all text on the player.", CAPTION, P.muted);
    if (ui_button(ui_row(f, CONTROL), "Factory reset", DANGER)) {
        if (a->device.connected) a->dialog = RESTORE;
        else worker_log("Read the player first.");
    }
}

static void home_screen(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_HOME, "Home screen");
    ui_copy(f, "Drag icons to swap places. Empty slots stay where you leave them. Settings always stays on the home screen.", CAPTION, P.muted);
    unsigned char *order = a->edit.home_order;
    int slot = -1, chip = -1;
    bool pressed = ui_enabled() && IsMouseButtonPressed(MOUSE_BUTTON_LEFT);
    for (int i=0; i<HOME_SLOTS; i+=2) {
        Rectangle row = ui_row(f, CONTROL+GAP);
        for (int j=0; j<2; j++) {
            int s = i+j, id = order[s];
            Rectangle r = ui_part(row, j, 2);
            Rectangle hide = {r.x+r.width-48,r.y+UNIT,44,CONTROL};
            if (ui_hover(r)) slot = s;
            ui_box(r, !id ? P.well : slot == s && a->drag >= 0 ? P.control : P.control);
            ui_text(id ? HOME_ITEM_NAMES[id] : "Empty", r.x+GAP,r.y+12,BODY, ui_enabled() && id ? P.ink : P.disabled,false);
            if (a->device.firmware_ok && id != a->device.home_order[s]) ui_mark(r.x+GAP,r.y+6);
            bool removable = id && id != HOME_SETTINGS_ID;
            if (removable) {
                ui_center(hide, "Hide", CAPTION, ui_enabled() ? P.accent : P.disabled, true);
                if (a->drag < 0 && ui_click(hide)) order[s] = 0;
            }
            if (pressed && ui_hover(r) && id && !(removable && ui_hover(hide))) a->drag = s;
        }
    }
    int hidden[HOME_SLOTS], count = 0;
    for (int id=1; id<=HOME_SLOTS; id++) if (!memchr(order,id,HOME_SLOTS)) hidden[count++] = id;
    ui_copy(f, count ? "Hidden icons. Drag onto a slot, or click to fill the first empty slot." : "No hidden icons.", CAPTION, P.muted);
    for (int i=0; i<count; i+=2) {
        Rectangle row = ui_row(f, CONTROL);
        for (int j=0; j<2 && i+j<count; j++) {
            Rectangle r = ui_part(row,j,2);
            int id = hidden[i+j];
            ui_box(r, ui_hover(r) ? P.hover : P.well);
            ui_center(r, HOME_ITEM_NAMES[id], BODY, P.muted, false);
            if (ui_hover(r)) chip = id;
            if (pressed && chip == id) a->drag = HOME_SLOTS+id;
        }
    }
    if (ui_enabled() && a->drag >= 0 && IsMouseButtonReleased(MOUSE_BUTTON_LEFT)) {
        if (a->drag < HOME_SLOTS && slot >= 0) {
            unsigned char old = order[slot];
            order[slot] = order[a->drag];
            order[a->drag] = old;
        } else if (a->drag >= HOME_SLOTS) {
            int id = a->drag-HOME_SLOTS;
            if (slot >= 0 && order[slot] == HOME_SETTINGS_ID)
                worker_log("Settings always stays on the home screen: drop the icon on another slot.");
            else if (slot >= 0) order[slot] = (unsigned char)id;
            else if (chip == id) {
                unsigned char *empty = memchr(order,0,HOME_SLOTS);
                if (empty) *empty = (unsigned char)id;
                else worker_log("No empty slot: hide an icon first, or drag this one onto an icon.");
            }
        }
        a->drag = -1;
    }
    if (ui_button(ui_row(f, CONTROL), "Factory order", SECONDARY)) home_factory(order);
}

/* Compact list rows (the player's radio lists, at desktop density): a name, an optional grey note after it,
 * and a radio mark at the right. */
enum { LIST_ROW = 34 };

static bool choice(Flow *f, const char *name, const char *note, bool active)
{
    Rectangle r = {f->x, f->y, f->w, LIST_ROW};
    f->y += LIST_ROW + 2;
    ui_box(r, ui_hover(r) ? P.control : P.panel);
    float x = r.x+PAD, ty = r.y+(LIST_ROW-CAPTION)/2, right = r.x+r.width-PAD-24;
    float nw = ui_width(name, CAPTION, true);
    ui_fit(name, x, ty, right-x, CAPTION, ui_enabled() ? (active ? P.value : P.ink) : P.disabled, true);
    if (note) ui_fit(note, x+nw+GAP, ty, right-x-nw-GAP, CAPTION, ui_enabled() ? P.muted : P.disabled, false);
    if (ui_painting()) {
        Vector2 center = {r.x+r.width-PAD-8, r.y+LIST_ROW/2};
        DrawRing(center, 7, 8.5f, 0, 360, 24, active ? P.accent : P.muted);
        if (active) DrawCircleV(center, 5, P.accent);
    }
    return ui_click(r);
}

static void player_language(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_LANGUAGE, "Player language");
    bool allowed = ui_enabled();
    bool known = a->device.connected && a->device.language_known;
    const Language *now = known ? lang_by_value(a->device.language) : NULL;
    char line[160];
    snprintf(line, sizeof line, !a->device.connected ? "Read the player to see its menu language."
                              : now ? "The player's menus are in %s." : "The player's menu language could not be read.",
             now ? now->name : "");
    ui_copy(f, line, CAPTION, P.muted);
    ui_enable(allowed && known);
    if (known && a->language < 0) a->language = a->device.language;
    for (int i = 0; i < LANG_COUNT; i++) {
        const Language *l = &LANGUAGES[i];
        bool current = known && l->value == a->device.language;
        if (choice(f, l->name, current ? "now on the player" : NULL, a->language == l->value)) a->language = l->value;
    }
    f->y += GAP;
    ui_enable(allowed && known && a->language >= 0 && a->language != a->device.language);
    if (ui_button(ui_row(f, CONTROL), "Set on the player", PRIMARY)) a->dialog = SET_LANGUAGE;
    ui_enable(allowed);
    ui_copy(f, "Languages the player does not have yet (for example Hungarian) will be added to this list.",
            CAPTION, P.muted);
}

static void languages(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_LANGUAGE, "Code pages for your language");
    for (int i=0; i<CS_PRESET_COUNT; i++)
        if (choice(f, CS_PRESETS[i].name, NULL, a->preset == i)) a->preset = i;
    f->y += GAP;
    ui_copy(f, CS_PRESETS[a->preset].languages, CAPTION, P.muted);
    Rectangle r = ui_row(f, CONTROL);
    if (ui_button(ui_part(r,0,2), "Use this preset", SECONDARY)) cs_apply_preset(a->edit.table, a->preset);
    if (ui_button(ui_part(r,1,2), "Factory setting", SECONDARY)) cs_factory(a->edit.table);
}

enum { ROW_STEP = LIST_ROW + 2, ROW_NUMBER = 32 };

static void replace_encoding(Window *a, int row, int item)
{
    char *slot = a->edit.table[row];
    memset(slot, 0, CS_SLOT_SIZE);
    snprintf(slot, CS_SLOT_SIZE, "%s", CS_COMMON[item].name);
    a->selected = row;
}

static void move_encoding(Window *a, int from, int to)
{
    char (*table)[CS_SLOT_SIZE] = a->edit.table;
    char saved[CS_SLOT_SIZE];
    memcpy(saved, table[from], sizeof saved);
    if (from < to) memmove(table[from], table[from+1], (to-from)*sizeof saved);
    if (from > to) memmove(table[to+1], table[to], (from-to)*sizeof saved);
    memcpy(table[to], saved, sizeof saved);
    a->selected = to;
}

static void arm_code_drag(Window *a, CodeSource source, int index, Rectangle handle)
{
    if (!ui_hover(handle) || !IsMouseButtonPressed(MOUSE_BUTTON_LEFT)) return;
    a->code_drag = (CodeDrag){source, index, GetMousePosition(), false};
    if (source == CODE_ORDER) a->selected = index;
}

/* One encoding, drawn the same in the pool and in the fallback order: the name, then what it covers. */
static void encoding_tile(Rectangle r, const char *name, bool lit)
{
    bool valid = cs_name_valid(name);
    const char *desc = valid ? cs_describe(name) : "Unknown encoding";
    ui_box(r, lit || ui_hover(r) ? P.control : P.panel);
    float x = r.x+GAP, y = r.y+(LIST_ROW-CAPTION)/2, end = r.x+r.width-UNIT;
    ui_fit(name, x, y, end-x, CAPTION, ui_enabled() ? P.ink : P.disabled, true);
    float dx = x+ui_width(name,CAPTION,true)+GAP;
    if (desc && end-dx > 18) ui_fit(desc, dx, y, end-dx, CAPTION, valid ? P.muted : P.danger, false);
}

/* The pool scrolls in complete rows, independently of the 21 aligned destinations. */
static void encoding_pool(Window *a, Rectangle bounds)
{
    if (!ui_painting()) {
        a->measured_pool = bounds;
        return;
    }
    Scroll *s = &a->pool_scroll;
    bool input = ui_enabled() && (ui_hover(bounds) || s->dragging) && a->code_drag.source == CODE_IDLE;
    ui_scroll(s, bounds, CS_COMMON_COUNT*ROW_STEP, input);
    int first = (int)roundf(s->offset/ROW_STEP);
    for (int n=0; n<CS_SLOTS && first+n<CS_COMMON_COUNT; n++) {
        int i = first+n;
        Rectangle row = {bounds.x, bounds.y+n*ROW_STEP, bounds.width-PAD, LIST_ROW};
        Rectangle arrow = {row.x+row.width-30, row.y+2, 28, LIST_ROW-4};
        Rectangle tile = {row.x, row.y, row.width-ROW_NUMBER, row.height};
        encoding_tile(tile, CS_COMMON[i].name, a->code_drag.source == CODE_POOL && a->code_drag.index == i);
        arm_code_drag(a, CODE_POOL, i, tile);
        ui_box(arrow, ui_hover(arrow) ? P.hover : P.control);
        float cx = arrow.x+arrow.width/2, cy = arrow.y+arrow.height/2;
        Color ink = ui_enabled() ? P.ink : P.disabled;
        DrawLineEx((Vector2){cx-6,cy}, (Vector2){cx+6,cy}, 1.5f, ink);
        DrawLineEx((Vector2){cx+1,cy-5}, (Vector2){cx+6,cy}, 1.5f, ink);
        DrawLineEx((Vector2){cx+6,cy}, (Vector2){cx+1,cy+5}, 1.5f, ink);
        if (ui_click(arrow)) replace_encoding(a, a->selected, i);
    }
    ui_scrollbar(s, bounds, CS_COMMON_COUNT*ROW_STEP);
}

static void fallback_row(Window *a, Rectangle r, int i)
{
    const char *name = a->edit.table[i];
    bool selected = i == a->selected;
    bool target = a->code_drag.moved && a->code_drag.source != CODE_IDLE && ui_hover(r);
    char num[8];
    snprintf(num, sizeof num, "%02d", i+1);
    ui_center((Rectangle){r.x, r.y, ROW_NUMBER, r.height}, num, CAPTION, selected ? P.value : P.muted, true);
    encoding_tile((Rectangle){r.x+ROW_NUMBER, r.y, r.width-ROW_NUMBER, r.height}, name, selected);
    arm_code_drag(a, CODE_ORDER, i, r); /* a press selects the row, a drag moves it */
    if (a->device.firmware_ok && strcmp(name,a->device.device_table[i])) ui_mark(r.x+4,r.y+6);
    if (target) {
        DrawRectangleRoundedLinesEx(r, .35f, 6, 2, P.home);
        if (IsMouseButtonReleased(MOUSE_BUTTON_LEFT)) {
            if (a->code_drag.source == CODE_POOL) replace_encoding(a, i, a->code_drag.index);
            else move_encoding(a, a->code_drag.index, i);
            a->code_drag.source = CODE_IDLE;
        }
    }
}

static void code_editor(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_SLIDERS, "Code page editor");
    ui_copy(f, "Drag an encoding from the left onto a row to replace it, or select a row and click an arrow. "
               "Drag a row on the right to reorder.", CAPTION, P.muted);
    Rectangle head = ui_row(f, LIST_ROW);
    Rectangle left = ui_part(head,0,2), right = ui_part(head,1,2);
    char order[48];
    snprintf(order,sizeof order,"Fallback order  /  Row %02d",a->selected+1);
    ui_text("Available encodings",left.x+GAP,left.y+GAP,CAPTION,P.ink,true);
    ui_text(order,right.x+UNIT,right.y+GAP,CAPTION,P.ink,true);
    ui_line(left.x,head.y+LIST_ROW,left.width);
    ui_line(right.x,head.y+LIST_ROW,right.width);

    encoding_pool(a,(Rectangle){left.x,f->y,left.width,CS_SLOTS*ROW_STEP});
    if (ui_painting()) {
        for (int i=0; i<CS_SLOTS; i++)
            fallback_row(a,(Rectangle){right.x,f->y+i*ROW_STEP,right.width,LIST_ROW},i);
    }

    f->y += CS_SLOTS*ROW_STEP+GAP;
    Rectangle actions = ui_row(f,CONTROL);
    /* Use full-width controls below both columns even at the 420px minimum. */
    if (ui_button(ui_part(actions,0,2),"Move up",SECONDARY) && a->selected > 0)
        move_encoding(a,a->selected,a->selected-1);
    if (ui_button(ui_part(actions,1,2),"Move down",SECONDARY) && a->selected < CS_SLOTS-1)
        move_encoding(a,a->selected,a->selected+1);
    if (ui_button(ui_row(f,CONTROL),"Undo my changes",SECONDARY) && a->device.firmware_ok) {
        memcpy(a->edit.table,a->device.device_table,sizeof a->edit.table);
    }
}

static void help(Window *a, Flow *f)
{
    (void)a;
    ui_heading(f, GLYPH_LANGUAGE, "How it works");
    ui_copy(f, "Old ID3v1 and ANSI ID3v2 tags need a code page to display their letters. Unicode tags always show correctly.", BODY, P.muted);
    ui_copy(f, "The player uses the first encoding that reads the whole title. The factory list starts with Chinese and contains only Asian encodings.", BODY, P.muted);
    ui_copy(f, "Choose your language, use the preset, then write to the player. European encodings accept almost any text, so old Chinese, Japanese or Korean tags may display incorrectly. Factory setting restores the original order.", BODY, P.muted);
}

typedef void (*CardBody)(Window *, Flow *);
typedef struct { CardBody body; Rectangle rect; } Card;
enum { FULL = -1 };
/* online: shown only while a player is read (or a job runs); offline: only while none is */
enum { ALWAYS, ONLINE, OFFLINE };
static const struct { CardBody body; Page page; int lane, when; } sections[] = {
    {connect_help,PLAYER,FULL,OFFLINE}, {connection,PLAYER,0,ONLINE}, {activity,PLAYER,1,ONLINE},
    {maintenance,MAINTENANCE,FULL,ALWAYS},
    {presets,PRESETS,0,ALWAYS}, {saved,PRESETS,1,ALWAYS}, {mods,FIXES,FULL,ALWAYS},
    {mods,FEATURES,0,ALWAYS}, {player_font,FEATURES,1,ALWAYS}, {touch_limits,FEATURES,1,ALWAYS},
    {home_screen,FEATURES,1,ALWAYS},
    {player_language,LANGUAGE,0,ALWAYS}, {languages,LANGUAGE,1,ALWAYS},
    {code_editor,LANGUAGE,FULL,ALWAYS}, {help,LANGUAGE,FULL,ALWAYS},
    {activity,LOG,FULL,ALWAYS}
};

static float body(Window *a, Card c)
{
    Flow f = {c.rect.x,c.rect.y,c.rect.width};
    c.body(a, &f);
    return f.y-c.rect.y;
}

static float content_width(float screen)
{
    return fminf(1320, screen-2*(screen<680 ? GAP : GUTTER));
}

static float rail_width(float screen)
{
    return screen >= 1024 ? 216 + PAD : 0;
}

/* The same settings index is a sidebar on desktop and a Pages menu in portrait. */
static void page_index(Window *a, Rectangle bounds, bool compact)
{
    bool enabled = a->backup && !a->busy && a->dialog == NONE;
    const float row_h = 56;
    float height = PAGE_COUNT*(row_h+UNIT)+GAP;
    Scroll *scroll = &a->menu_scroll;
    ui_scroll(scroll, bounds, height, enabled);
    ui_pass(true, enabled, bounds);
    BeginScissorMode((int)bounds.x,(int)bounds.y,(int)bounds.width,(int)bounds.height);
    float right_gap = height > bounds.height ? PAD : 0;
    for (int i = 0; i < PAGE_COUNT; i++) {
        Rectangle r = {bounds.x, bounds.y+UNIT+i*(row_h+UNIT)-scroll->offset, bounds.width-right_gap, row_h};
        bool active = a->page == (Page)i;
        ui_box(r, ui_hover(r) ? P.hover : P.panel);
        ui_badge(pages[i].icon, r.x+12, r.y+(row_h-36)/2, enabled || active ? P.accent : P.control);
        ui_text(pages[i].name, r.x+60, r.y+(row_h-BODY)/2, BODY,
                active ? P.value : enabled ? P.ink : P.disabled, false);
        if (active) {
            Vector2 dot = {r.x+r.width-18,r.y+row_h/2};
            DrawRing(dot, 7, 8.5f, 0, 360, 24, P.accent);
            DrawCircleV(dot, 5, P.accent);
        }
        if (ui_click(r)) {
            a->page = (Page)i;
            a->drag = -1;
            a->code_drag.source = CODE_IDLE;
            if (compact) a->menu_open = false;
        }
    }
    EndScissorMode();
    ui_scrollbar(scroll, bounds, height);
}

static void workspace(Window *a, Rectangle view)
{
    Card cards[sizeof sections/sizeof sections[0]];
    int n = 0;
    float w = content_width(view.width), x = (view.width-w)/2;
    float rail = rail_width(view.width);
    if (rail) {
        a->menu_open = false;
        page_index(a, (Rectangle){x,view.y,rail-PAD,view.height}, false);
        x += rail;
        w -= rail;
    } else if (a->menu_open) {
        page_index(a, (Rectangle){x,view.y,w,view.height}, true);
        return;
    }
    view.x = x-UNIT;
    view.width = w+2*UNIT;
    /* Leave the right-hand rail outside the last control's hit area. */
    w -= GAP;
    bool two = w >= 760;
    bool interactive = a->dialog == NONE && !a->busy;
    float lanes[2] = {GAP,GAP};
    ui_pass(false, false, view);
    bool online = a->device.connected || a->busy;
    for (unsigned i=0; i<sizeof sections/sizeof sections[0]; i++) {
        if (sections[i].page != a->page) continue;
        if ((sections[i].when == ONLINE && !online) || (sections[i].when == OFFLINE && online)) continue;
        int lane = two ? sections[i].lane : FULL;
        float cw = lane == FULL ? w : (w-PAD)/2;
        float y = lane == FULL ? fmaxf(lanes[0],lanes[1]) : lanes[lane];
        Card c = {sections[i].body,{x+(lane == 1 ? cw+PAD : 0),y,cw,0}};
        c.rect.height = body(a, c);
        cards[n++] = c;
        float bottom = y+c.rect.height+PAD;
        if (lane != 1) lanes[0] = bottom;
        if (lane != 0) lanes[1] = bottom;
    }
    float height = fmaxf(lanes[0],lanes[1]);
    Scroll *s = &a->scroll[a->page];
    if (a->page == LOG && worker_log_count() != a->log_seen) { /* follow new lines */
        a->log_seen = worker_log_count();
        s->offset = height;
    }
    CodeDrag *drag = &a->code_drag;
    Vector2 mp = GetMousePosition();
    if (!interactive || !a->backup || a->page != LANGUAGE || a->menu_open || IsKeyPressed(KEY_ESCAPE))
        drag->source = CODE_IDLE;
    if (drag->source != CODE_IDLE && !drag->moved)
        drag->moved = fabsf(mp.x-drag->start.x) + fabsf(mp.y-drag->start.y) >= 5;
    bool code_moving = drag->source != CODE_IDLE && drag->moved;
    if ((a->drag >= 0 || code_moving) && IsMouseButtonDown(MOUSE_BUTTON_LEFT) && CheckCollisionPointRec(mp, view)) {
        if (mp.y < view.y + GUTTER) s->offset -= 240 * GetFrameTime();
        if (mp.y > view.y + view.height - GUTTER) s->offset += 240 * GetFrameTime();
    }
    /* Give the pool first use of the wheel while it has more entries in that direction.
     * Its bounds from measurement are in content coordinates, independent of window size. */
    Rectangle pool = a->measured_pool;
    pool.y += view.y-roundf(s->offset);
    float wheel = GetMouseWheelMove();
    bool over_pool = a->page == LANGUAGE && interactive && a->backup && !code_moving &&
                     CheckCollisionPointRec(mp,view) && CheckCollisionPointRec(mp,pool);
    bool pool_wheel = over_pool && ((wheel > 0 && a->pool_scroll.offset > 0) ||
                                   (wheel < 0 && a->pool_scroll.offset < (CS_COMMON_COUNT-CS_SLOTS)*ROW_STEP));
    ui_scroll(s, view, height, a->dialog == NONE && !pool_wheel);
    ui_pass(true, interactive && a->backup, view);
    BeginScissorMode((int)view.x,(int)view.y,(int)view.width,(int)view.height);
    float origin = view.y-roundf(s->offset);
    for (int i=0; i<n; i++) {
        Card c = cards[i];
        c.rect.y += origin;
        if (!CheckCollisionRecs(c.rect, view)) continue;
        ui_enable(interactive && a->backup && (!code_moving || c.body == code_editor));
        body(a, c);
    }
    if (IsMouseButtonDown(MOUSE_BUTTON_LEFT)) {
        const char *label = NULL;
        char action[96];
        if (a->drag >= 0) {
            int id = a->drag >= HOME_SLOTS ? a->drag-HOME_SLOTS : a->edit.home_order[a->drag];
            label = HOME_ITEM_NAMES[id];
        } else if (code_moving) {
            const char *encoding = drag->source == CODE_POOL ? CS_COMMON[drag->index].name : a->edit.table[drag->index];
            snprintf(action, sizeof action, "%s  /  %s", encoding, drag->source == CODE_POOL ? "Replace row" : "Move row");
            label = action;
        }
        if (label) {
            float width = ui_width(label,CAPTION,true)+PAD;
            Rectangle ghost = {fminf(fmaxf(mp.x+12,view.x),view.x+view.width-width),
                               fmaxf(view.y, fminf(mp.y-LIST_ROW-6,view.y+view.height-LIST_ROW)),width,LIST_ROW};
            ui_box(ghost,P.dialog);
            ui_center(ghost,label,CAPTION,P.ink,true);
        }
    } else {
        a->drag = -1;
        drag->source = CODE_IDLE;
    }
    EndScissorMode();
    ui_scrollbar(s, view, height);
}

/* A handset glyph, a plain status label and a second line for firmware or USB
 * activity follow the black player status bar. Each state also has a distinct mark. */
static void connection_indicator(const Window *a, float right, float height)
{
    const char *title, *detail;
    Color accent;
    bool reading = a->reading && a->busy;
    if (a->present && (reading || (!a->device.connected && !a->busy))) {
        title = "Player found";
        detail = reading ? "Reading over USB" : "USB detected";
        accent = P.usb;
    } else if (a->busy) {
        title = "Working";
        detail = reading ? "Reading over USB" : "Job in progress";
        accent = P.pending;
    } else if (a->device.connected) {
        title = "M3 Pro connected";
        detail = a->device.firmware_ok ? "FW1.1.1" : "Unsupported firmware";
        accent = a->device.firmware_ok ? P.home : P.danger;
    } else {
        title = "Not connected";
        detail = "Waiting for USB";
        accent = P.disabled;
    }
    float w = fmaxf(ui_width(title,BODY,true),ui_width(detail,CAPTION,false));
    float tx = right-w, top = (height-BODY-CAPTION)/2;
    Rectangle device = {tx-36,(height-34)/2,22,34};
    DrawRectangleRoundedLinesEx(device,.38f,8,2,accent);
    Vector2 mid = {device.x+11,device.y+14};
    DrawLineEx((Vector2){mid.x-3,device.y+28},(Vector2){mid.x+3,device.y+28},2,accent);
    if (a->busy) {
        float angle = (float)fmod(GetTime()*200,360);
        DrawRing(mid,4,6,angle,angle+240,18,accent);
    } else if (a->device.connected && a->device.firmware_ok) {
        DrawLineEx((Vector2){mid.x-6,mid.y},(Vector2){mid.x-2,mid.y+4},2,accent);
        DrawLineEx((Vector2){mid.x-2,mid.y+4},(Vector2){mid.x+6,mid.y-5},2,accent);
    } else if (a->device.connected) {
        DrawLineEx((Vector2){mid.x,mid.y-5},(Vector2){mid.x,mid.y+1},2,accent);
        DrawCircleV((Vector2){mid.x,mid.y+5},1.4f,accent);
    } else if (a->present) DrawCircleLinesV(mid,4,accent);
    else DrawLineEx((Vector2){mid.x-5,mid.y},(Vector2){mid.x+5,mid.y},2,accent);
    ui_text(title,tx,top,BODY,P.ink,true);
    ui_text(detail,tx,top+BODY,CAPTION,accent,false);
}

static float header(Window *a, Rectangle screen)
{
    float w = content_width(screen.width), x = (screen.width-w)/2;
    float rail = rail_width(screen.width);
    const float status_h = 56, title_h = 56;
    ui_pass(true, a->backup && !a->busy && a->dialog == NONE, screen);
    Rectangle home = {x, 0, 108, status_h};
    Color home_color = ui_enabled() || a->page == PLAYER ? P.home : P.disabled;
    float hx = x+10, hy = (status_h-20)/2;
    DrawTriangle((Vector2){hx+10,hy},(Vector2){hx-1,hy+10},(Vector2){hx+21,hy+10},home_color);
    DrawRectangleRec((Rectangle){hx+2,hy+9,16,10},home_color);
    DrawRectangleRec((Rectangle){hx+8,hy+13,4,6},P.canvas);
    ui_text("m3pfix", x+40, (status_h-BODY)/2, BODY, P.ink, true);
    if (ui_click(home)) {
        a->page = PLAYER;
        a->menu_open = false;
        a->drag = -1;
    }
    connection_indicator(a,x+w-GAP,status_h);
    if (rail) {
        DrawRectangleRec((Rectangle){x,status_h,rail-PAD,title_h},P.panel);
        ui_text("Pages",x+PAD,status_h+(title_h-SECTION)/2,SECTION,P.ink,false);
    }
    Rectangle title = {x+rail,status_h,w-rail,title_h};
    DrawRectangleRec(title,P.panel);
    const char *name = !rail && a->menu_open ? "Pages" :
                       a->page == LANGUAGE ? "Language & code pages" : pages[a->page].name;
    int size = !rail && ui_width(name,TITLE,false) > title.width-112 ? SECTION : TITLE;
    ui_text(name,title.x+PAD,title.y+(title_h-size)/2,size,P.ink,false);
    if (!rail) {
        Rectangle menu = {title.x+title.width-88,title.y+GAP,80,title_h-2*GAP};
        ui_box(menu, ui_hover(menu) ? P.hover : P.control);
        ui_center(menu, a->menu_open ? "Close" : "Pages", BODY, ui_enabled() ? P.ink : P.disabled, false);
        if (ui_click(menu)) {
            a->menu_open = !a->menu_open;
            a->drag = -1;
            a->code_drag.source = CODE_IDLE;
        }
    }
    return status_h + title_h;
}

static float footer(Window *a, Rectangle screen, bool draw)
{
    if (a->page == PLAYER && !a->device.connected && !a->busy) return 0; /* only the connection help there */
    char why[300];
    int bad = cs_validate(a->edit.table,why,sizeof why);
    bool changed = pending(a);
    const char *state = bad>=0 ? why : changed ? "Changes not yet written" : !a->backup ? "Full backup required" :
                        a->device.firmware_ok ? "No pending changes" : "Read the player to compare settings";
    if (a->busy) {
        worker_log_line(worker_log_count()-1,why,sizeof why);
        state = why;
    }
    float w = content_width(screen.width), x = (screen.width-w)/2;
    bool wide = w>=740;
    float actions = wide ? 324 : w;
    float textw = wide ? w-actions-GUTTER : w;
    ui_pass(false,false,screen);
    float lines = ui_wrap(state,0,0,textw-PAD,CAPTION,P.muted,false);
    float h = wide ? fmaxf(CONTROL,lines)+2*PAD : lines+CONTROL+GAP+2*PAD;
    if (!draw) return h;
    float y = screen.height-h;
    ui_pass(true,a->dialog == NONE && !a->menu_open && a->backup && !a->busy,screen);
    DrawRectangleRec((Rectangle){0,y,screen.width,h},P.canvas);
    ui_line(0,y,screen.width);
    Color color = a->busy ? P.accent : bad>=0 ? P.danger : changed ? P.pending : P.muted;
    float ty = wide ? y+(h-lines)/2 : y+PAD;
    DrawCircleV((Vector2){x+4,ty+CAPTION/2+1},3.5f,color);
    ui_wrap(state,x+PAD,ty,textw-PAD,CAPTION,color,false);
    Rectangle row = {x+w-actions,screen.height-PAD-CONTROL,actions,CONTROL};
    if (ui_button(ui_part(row,0,2),"Undo all changes",SECONDARY) && a->device.firmware_ok) {
        pp_wanted_from_state(&a->device,&a->edit);
    }
    if (ui_button(ui_part(row,1,2),"Write to player",PRIMARY)) request_write(a);
    return h;
}

/* While a full backup runs, a panel over the whole window says so, with its progress; afterwards it says
 * where the backup is (or that it failed) until OK. */
static void backup_panel(Window *a, Rectangle screen)
{
    BackupProgress b;
    backup_progress(&b);
    bool running = a->busy && worker_job() == JOB_BACKUP;
    if (running && !a->backup_shown) { a->backup_shown = true; a->backup_t0 = GetTime(); }
    if (!a->device.connected) a->backup_later = false;          /* ask again at the next connection */
    if (!a->backup_shown && !a->busy && a->device.connected && !a->backup && !a->backup_later) {
        /* the first contact with a player: say what m3pfix does, and let the user start the backup */
        const char *t1 = "Before anything else, m3pfix makes a full backup of your player.";
        const char *t2 = "It copies the whole memory of the player (every NAND partition and /data) into a zip file "
                         "on this PC, in m3pfix-data\\backups. It only reads: nothing on the player changes. It takes "
                         "about a minute and a half; keep the player connected until it is done.";
        const char *t3 = "Until this backup exists, m3pfix changes nothing on the player. With it, the player can always "
                         "be brought back to the state it is in now.";
        float w = fminf(600, screen.width-2*PAD), inner = w-2*GUTTER;
        ui_pass(false,false,screen);
        float h1 = ui_wrap(t1,0,0,inner,BODY,P.ink,true), h2 = ui_wrap(t2,0,0,inner,BODY,P.ink,false);
        float h3 = ui_wrap(t3,0,0,inner,BODY,P.ink,false);
        float h = 2*GUTTER + SECTION + PAD + h1 + PAD + h2 + PAD + h3 + 2*PAD + CONTROL;
        Rectangle box = {(screen.width-w)/2,(screen.height-h)/2,w,h};
        ui_pass(true,a->dialog == NONE,screen);
        DrawRectangleRec(screen,P.veil);
        ui_box(box,P.dialog);
        float x = box.x+GUTTER, y = box.y+GUTTER;
        ui_center((Rectangle){x,y,inner,SECTION},"Your M3 Pro is connected",SECTION,P.ink,false);
        y += SECTION+PAD;
        ui_wrap(t1,x,y,inner,BODY,P.ink,true);   y += h1+PAD;
        ui_wrap(t2,x,y,inner,BODY,P.ink,false);  y += h2+PAD;
        ui_wrap(t3,x,y,inner,BODY,P.muted,false);
        float bw = fminf(260,(inner-GAP)*0.6f), lw = inner-bw-GAP;
        Rectangle start = {x, box.y+h-GUTTER-CONTROL, bw, CONTROL}, later = {x+bw+GAP, start.y, lw, CONTROL};
        if (ui_button(start,"Start the full backup",PRIMARY)) worker_start(JOB_BACKUP,NULL);
        if (ui_button(later,"Not now",SECONDARY)) a->backup_later = true;
        return;
    }
    if (!a->backup_shown) return;
    float w = fminf(600, screen.width-2*PAD), inner = w-2*GUTTER;
    const char *title = running ? "Full backup in progress"
                      : b.ok ? "Full backup complete" : "Full backup failed";
    char line1[400], line2[300], file[200] = "";
    if (running) {
        snprintf(line1, sizeof line1, "m3pfix is copying the whole memory of the player (every NAND partition and /data) "
                 "into a zip file on this PC. It only reads: nothing on the player changes.");
        snprintf(line2, sizeof line2, "Do not unplug the player and do not close m3pfix until it is done. "
                 "It takes about a minute and a half.");
    } else if (b.ok) {
        backup_exists(file, sizeof file);
        snprintf(line1, sizeof line1, "The whole player is saved in m3pfix-data\\backups\\%s on this PC. "
                 "The other controls are unlocked now.", file);
        snprintf(line2, sizeof line2, "Keep this file: with it the player can be brought back to this state.");
    } else {
        worker_log_line(worker_log_count()-1, line2, sizeof line2);
        snprintf(line1, sizeof line1, "The backup did not finish and its file was deleted. The player was not changed. "
                 "Check the cable and ADB, then press \"Full backup (zip)\" on the Player page.");
    }
    ui_pass(false,false,screen);
    float h1 = ui_wrap(line1,0,0,inner,BODY,P.ink,false), h2 = ui_wrap(line2,0,0,inner,BODY,P.ink,false);
    float bar = running ? 2*PAD + 12 + CAPTION + UNIT : 0;
    float h = 2*GUTTER + SECTION + PAD + h1 + PAD + h2 + bar + (running ? 0 : PAD + CONTROL);
    Rectangle box = {(screen.width-w)/2,(screen.height-h)/2,w,h};
    ui_pass(true,!running,screen);
    DrawRectangleRec(screen,P.veil);
    ui_box(box,P.dialog);
    float x = box.x+GUTTER, y = box.y+GUTTER;
    ui_center((Rectangle){x,y,inner,SECTION},title,SECTION,running ? P.ink : b.ok ? P.home : P.danger,false);
    y += SECTION+PAD;
    ui_wrap(line1,x,y,inner,BODY,P.ink,false);
    y += h1+PAD;
    ui_wrap(line2,x,y,inner,BODY,running ? P.pending : P.muted,false);
    y += h2;
    if (running) {
        y += 2*PAD;
        float frac = b.total ? (float)((double)b.done/(double)b.total) : 0;
        if (frac > 1) frac = 1;
        Rectangle track = {x,y,inner,12};
        DrawRectangleRounded(track,1,8,P.control);
        if (frac > 0) DrawRectangleRounded((Rectangle){x,y,fmaxf(12,inner*frac),12},1,8,P.accent);
        y += 12+UNIT;
        int secs = (int)(GetTime()-a->backup_t0);
        char detail[200];
        if (b.parts && b.done < b.total)
            snprintf(detail, sizeof detail, "%d %%  -  partition %d of %d (%s)  -  %llu of %llu MB  -  %d:%02d",
                     (int)(frac*100), b.part, b.parts, b.part_name, b.done>>20, b.total>>20, secs/60, secs%60);
        else
            snprintf(detail, sizeof detail, "%d %%  -  %s  -  %d:%02d", (int)(frac*100), b.stage, secs/60, secs%60);
        ui_fit(detail,x,y,inner,CAPTION,P.muted,false);
    } else {
        Rectangle ok = {box.x+(w-160)/2, box.y+h-GUTTER-CONTROL, 160, CONTROL};
        if (ui_button(ok,"OK",PRIMARY) || IsKeyPressed(KEY_ENTER) || IsKeyPressed(KEY_ESCAPE)) a->backup_shown = false;
    }
}

static void dialog(Window *a, Rectangle screen, bool accept_input)
{
    const char *title = "", *msg = "", *primary = "";
    char font_msg[900];
    ButtonStyle style = DIALOG_PRIMARY;
    switch (a->dialog) {
    case WRITE:
        title = "Write to player"; primary = "Write and restart";
        msg = "The player will stop. The code pages, fixes, touch limits and home order are written and checked. If the check fails, the old bytes are put back automatically.\n\n"
              "Do not unplug the cable until the log says it is done.\n\n"
              "The player saves settings only when switched off normally. Changes since the last power-off will be lost. If you changed any settings, switch the player off and on first.";
        break;
    case ADB:
        title = a->device.adb_permanent ? "Turn permanent ADB off" : "Turn permanent ADB on";
        primary = a->device.adb_permanent ? "Turn off" : "Turn on";
        msg = a->device.adb_permanent ? "The boot script is removed. After the next restart, ADB needs the 10-tap trick again."
            : "A small boot script switches USB ADB on at every start, as the 10-tap trick does. Factory scripts are unchanged. Turning it off removes the script.";
        break;
    case RESTART:
        title = "Restart player"; primary = "Restart"; style = DIALOG_DANGER;
        msg = "The player reboots. Without permanent ADB, enable ADB again afterwards to make further changes.\n\n"
              "Settings changed since the last normal power-off are lost. The player saves them only when switched off.";
        break;
    case RESTORE:
        title = "Factory font reset"; primary = "Restore"; style = DIALOG_DANGER;
        msg = "The configuration is pointed at the factory font again, any custom font is deleted and the player reboots.\n\n"
              "Settings changed since the last normal power-off are lost.";
        break;
    case INSTALL:
        title = "Use this font on the player"; primary = "Install";
        snprintf(font_msg,sizeof font_msg,"%s, %.1f MB\nAccented Latin %d/%d, Cyrillic %d/%d, Greek %d/%d, Chinese/Japanese/Korean %d/%d.\n\n"
                 "Missing letters appear empty in song titles and menus. The font goes to the data partition and the player reboots. If the player does not start with the font, the boot script restores the factory font.\n\n"
                 "Settings changed since the last normal power-off are lost.",a->font.name,a->font.size/1048576.0,
                 a->font.latin,a->font.latin_total,a->font.cyrillic,a->font.cyrillic_total,a->font.greek,a->font.greek_total,a->font.cjk,a->font.cjk_total);
        msg = font_msg;
        break;
    case SET_LANGUAGE: {
        const Language *l = lang_by_value(a->language);
        title = "Change the player's language"; primary = "Change and restart";
        snprintf(font_msg,sizeof font_msg,"The player stops, its menu language is set to %s, and it restarts in it.\n\n"
                 "Settings changed since the last normal power-off are lost. The player saves them only when switched off.",
                 l ? l->name : "?");
        msg = font_msg;
        break;
    }
    case NONE: return;
    }
    float w = fminf(560,screen.width-2*PAD), inner = w-2*GUTTER;
    ui_pass(false,false,screen);
    float body_h = ui_wrap(msg,0,0,inner-PAD,BODY,P.muted,false);
    float visible = fminf(body_h,screen.height-2*PAD-2*GUTTER-SECTION-2*PAD-CONTROL);
    float h = 2*GUTTER+SECTION+2*PAD+visible+CONTROL;
    Rectangle box = {(screen.width-w)/2,(screen.height-h)/2,w,h};
    ui_pass(true,accept_input,screen);
    DrawRectangleRec(screen,P.veil);
    ui_box(box,P.dialog);
    float x = box.x+GUTTER, y = box.y+GUTTER;
    ui_center((Rectangle){x,y,inner,SECTION},title,SECTION,P.ink,false);
    Rectangle view = {x,y+SECTION+PAD,inner,visible};
    static Scroll scroll;
    if (!accept_input) scroll = (Scroll){0};
    ui_scroll(&scroll,view,body_h,accept_input);
    BeginScissorMode((int)view.x,(int)view.y,(int)ceilf(view.width),(int)ceilf(view.height));
    ui_wrap(msg,x,view.y-scroll.offset,inner-PAD,BODY,P.ink,false);
    EndScissorMode();
    ui_scrollbar(&scroll,view,body_h);
    /* A shared action strip and single-pixel dividers follow the player's Yes/No dialog. */
    bool write = a->dialog == WRITE;
    Rectangle row = {box.x, view.y+view.height+PAD, w, CONTROL+GUTTER};
    float first_width = write ? fmaxf(w/3, ui_width(primary,BODY,true)+PAD) : w/2;
    float rest = (w-first_width)/(write ? 2 : 1);
    Rectangle first = {row.x,row.y,first_width,row.height};
    Rectangle second = {row.x+first_width,row.y,rest,row.height};
    Rectangle cancel = write ? (Rectangle){second.x+rest,row.y,rest,row.height} : second;
    ui_line(row.x,row.y,w);
    DrawRectangleRec((Rectangle){second.x,row.y,1,row.height-2},P.control);
    if (write) DrawRectangleRec((Rectangle){cancel.x,row.y,1,row.height-2},P.control);
    bool yes = ui_button(first,primary,style);
    bool only = write && ui_button(second,"Write only",DIALOG_ACTION);
    if (ui_button(cancel,"Cancel",DIALOG_ACTION) || (accept_input && IsKeyPressed(KEY_ESCAPE))) a->dialog = NONE;
    if (yes || only) {
        switch (a->dialog) {
        case WRITE: worker_start(only ? JOB_APPLY : JOB_APPLY_REBOOT,&a->edit); break;
        case ADB: worker_start(a->device.adb_permanent ? JOB_ADB_OFF : JOB_ADB_ON,NULL); break;
        case INSTALL: worker_start(JOB_FONT_INSTALL,NULL); break;
        case RESTORE: worker_start(JOB_FONT_FACTORY,NULL); break;
        case RESTART: worker_start(JOB_REBOOT,NULL); break;
        case SET_LANGUAGE: worker_start_language(a->language); break;
        case NONE: break;
        }
        a->dialog = NONE;
    }
}

int main(void)
{
    SetConfigFlags(FLAG_WINDOW_RESIZABLE | FLAG_MSAA_4X_HINT);
    InitWindow(1120,800,"m3pfix - FiiO M3 Pro (FW1.1.1)");
    if (!IsWindowReady()) return 1;
    SetWindowMinSize(420,540);
    SetExitKey(KEY_NULL);
    SetTargetFPS(60);
    ui_init();
    worker_init();
    worker_log("Welcome. Switch ADB on at the player: Settings > System settings > About M3 Pro, tap the 3rd row "
               "(SD card size) 10 times. m3pfix then reads the player by itself.");
    Window app = {.preset=1,.drag=-1,.language=-1};
    factory(&app.edit);
    app.backup = backup_exists(NULL,0);
    while (!WindowShouldClose()) {
        Dialog before = app.dialog;
        update_player(&app);
        drops(&app);
        ui_frame();
        Rectangle screen = {0,0,(float)GetScreenWidth(),(float)GetScreenHeight()};
        BeginDrawing();
        ClearBackground(P.canvas);
        ui_pass(true,true,screen);
        float top = header(&app,screen);
        float bottom = footer(&app,screen,false);
        workspace(&app,(Rectangle){0,top,screen.width,screen.height-top-bottom});
        footer(&app,screen,true);
        dialog(&app,screen,before == app.dialog);
        backup_panel(&app,screen);
        EndDrawing();
    }
    ui_close();
    CloseWindow();
    return 0;
}
