/* m3pfix desktop UI. Jobs, validation and device snapshots belong to the existing core. */
#include <math.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "ui.h"
#include "backup.h"
#include "filedlg.h"
#include "firmware.h"
#include "font.h"
#include "i18n.h"
#include "version.h"
#include "language.h"
#include "settings.h"
#include "eq.h"
#include "worker.h"

#define P ui_color

typedef enum { PLAYER, MAINTENANCE, FIXES, FEATURES, EQ, LANGUAGE, LOG, PAGE_COUNT } Page;
typedef enum { NONE, WRITE, RESTART, ADB, INSTALL, RESTORE, SET_SLOTS, WINDOW_LANGUAGE } Dialog;
typedef enum { CODE_IDLE, CODE_POOL, CODE_ORDER, LANG_POOL, LANG_ORDER, EQ_ORDER } CodeSource; /* what is dragged */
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
    Rectangle measured_lang_pool; /* the same for the language list's pool */
    Scroll lang_pool_scroll;
    CodeDrag code_drag;
    int selected, preset, drag;
    int language;      /* the menu language picked on the Language page (a value of language.h), -1 = none */
    int log_seen;      /* log lines when the Log page last scrolled to its end */
    float switches[MOD_COUNT], adb_switch, marquee_sw[MARQUEE_PARTS], dt_sw[5], lock_sw[2], barhl_sw, bar_sw, slider_sw;
    char settings_path[600], settings_note[2400];
    bool settings_failed; /* the note says that saving or loading failed */
    int read_retries; /* automatic reads after a failed one (update_player) */
    int ui_language;  /* a window language picked in the language menu, applied before the next frame; -1 = none */
    LangSlots slots;  /* the player's language list being edited (F23) */
    bool slots_loaded; /* slots was taken from the player after its last read */
    int slot_sel;      /* the selected place in that list */
    int eq_sel;        /* F4: the selected EQ slot: 0-6 the presets, 7-9 Custom 1-3 */
    bool eq_typing;    /* the name field of the selected preset has the keyboard */
    int eq_node;       /* the band whose point on the curve is being dragged, or -1 */
    char eq_path[640], eq_note[1400];
    bool eq_failed;
} Window;

/* The switches in the order of how much they matter to most owners: freezes and hangs first. N2 (ADB in file
 * transfer mode) is on the Maintenance page. */
static const int FIX_ORDER[] = {MOD_AUTOSAVE, MOD_SCANWAIT, MOD_RESUME, MOD_SEEKWAIT, MOD_SEEKPOS, MOD_SEEKCLICK, MOD_UTF8, MOD_SKIPLIMIT, MOD_SDMOUNT,
                                MOD_GAPLESS, MOD_SHUFFLEGAP, MOD_EQGAIN, MOD_BOTTOMTAP, MOD_LOCKSCREEN, MOD_LOGFLUSH, MOD_COVERNOTE, MOD_COVERFAST, MOD_FOLDERPIC, MOD_CLOCKKEEP};
static const int FEATURE_ORDER[] = {MOD_CUEMULTI, MOD_CUEFOLDER, MOD_CUETRACKNO, MOD_REPLAYGAIN, MOD_BITRATE, MOD_SCANCANCEL, MOD_RESUMEPAUSE, MOD_WAKENP, MOD_LISTPAD};
/* the letter bar's own switches, under "Letter bar" in the Slider block (F9 is the block itself) */
static const int LETTERBAR_ORDER[] = {MOD_LETTERBAR, MOD_FOLDERLET};
/* the optional features (not in the "Recommended" preset): a group of their own at the bottom of the Features page */
static const int OPTIONAL_ORDER[] = {MOD_NODELETE, MOD_TOUCHWAKE, MOD_NOHOMESWIPE};
_Static_assert(sizeof FIX_ORDER / sizeof FIX_ORDER[0] + sizeof FEATURE_ORDER / sizeof FEATURE_ORDER[0] +
               sizeof OPTIONAL_ORDER / sizeof OPTIONAL_ORDER[0] + sizeof LETTERBAR_ORDER / sizeof LETTERBAR_ORDER[0] + 3 == MOD_COUNT,
               "every mod must be on a page");

static const struct { const char *name; Icon icon; } pages[PAGE_COUNT] = {
    [PLAYER] = {N_("Player"), GLYPH_PLAYER}, [MAINTENANCE] = {N_("Maintenance"), GLYPH_CLOCK},
    [FIXES] = {N_("Bug fixes"), GLYPH_FIX}, [EQ] = {N_("Equalizer"), GLYPH_SLIDERS},
    [FEATURES] = {N_("Features"), GLYPH_FEATURE}, [LANGUAGE] = {N_("Language"), GLYPH_LANGUAGE},
    [LOG] = {N_("Log"), GLYPH_LOG}
};

enum { LIST_ROW = 34 };
static bool stepper(Rectangle r, const char *value, int *dir);
static bool choice_row(Flow *f, const char *title, const char *value, bool changed, int *dir);

static void factory(PatchWanted *w)
{
    cs_factory(w->table);
    memset(w->mod_on, 0, sizeof w->mod_on);
    home_factory(w->home_order);
    touch_factory(w->touch);
    w->marquee = 0;
    dt_off(&w->dt);
    w->lockui = 0;
    w->barhl_off = w->bar_off = w->slider_off = false;
    w->hold = 0;
    w->scroff[0] = w->scroff[1] = 0;
    eq_factory(&w->eq);
}

/* a switch that stays on while the player holds an older version of it: the write updates it */
static bool old_kept(const Window *a)
{
    for (int m = 0; m < MOD_COUNT; m++)
        if (a->device.mod_old[m] && a->edit.mod_on[m]) return true;
    return false;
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
            memcmp(w->mod_on, s->mod_on, sizeof w->mod_on) || old_kept(a) ||
            memcmp(w->home_order, s->home_order, sizeof w->home_order) ||
            memcmp(w->touch, s->touch, sizeof w->touch) || w->marquee != s->marquee || !dt_equal(&w->dt, &s->dt) || (s->dt.old && w->dt.on) || w->lockui != s->lockui || (w->mod_on[MOD_BARMARKS] && ((!w->bar_off && w->barhl_off != s->barhl_off) || w->bar_off != s->bar_off || w->slider_off != s->slider_off || s->slider_old || w->hold != s->hold)) ||
            memcmp(w->scroff, s->scroff, sizeof w->scroff) || (s->scroff_old && (w->scroff[0] || w->scroff[1])) ||
            (s->marquee_old && w->marquee) ||
            !eq_curves_equal(&w->eq, &s->eq) || !eq_customs_equal(&w->eq, &s->eq) ||
            (s->eq_names_known && !eq_names_equal(&w->eq, &s->eq)));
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

/* The header text for a connected player: a failed read (for example while the player is still starting after a
 * restart) is not an unsupported firmware. */
static const char *firmware_text(const Window *a)
{
    return a->device.firmware_ok ? "FW1.1.1" : a->device.firmware_unknown ? T("Unsupported firmware") : T("Not read yet");
}

/* The screenshot mode, for checking the window's languages without a player (and without touching USB):
 * M3PFIX_SCREENSHOT=<file name> saves the window into the working folder after a few frames and quits;
 * M3PFIX_SHOT_PAGE=<0..6> picks the page, M3PFIX_SHOT_MENU=1 opens the language menu, M3PFIX_SHOT_SCROLL=<pixels>
 * scrolls the page, M3PFIX_SHOT_PLAYER=1 shows a read player (factory state, nothing real), and the backup counts as
 * done. */
static const char *shot_file;

static void update_player(Window *a)
{
    static double next_check;
    int old_language = a->device.language_known ? a->device.language : -1;
    LangSlots old_slots;
    memcpy(old_slots, a->device.lang_slots, sizeof old_slots);
    bool old_known = a->device.lang_slots_known;
    bool snapshot = worker_take_state(&a->device);
    if (snapshot && a->device.firmware_ok) pp_wanted_from_state(&a->device, &a->edit);
    if (snapshot) {
        /* the language list and the chosen language start again from what the player has, but only when that
         * changed: after a failed write (or a plain re-read) the edits stay */
        bool lang_changed = !a->device.language_known || a->device.language != old_language;
        bool slots_changed = !a->device.lang_slots_known || !old_known ||
                             !slots_equal((const char (*)[8])old_slots, (const char (*)[8])a->device.lang_slots);
        if (lang_changed) a->language = -1;
        if (slots_changed) a->slots_loaded = false;
        a->code_drag.source = CODE_IDLE;
        a->reading = false;
    }
    if (snapshot || IsMouseButtonPressed(MOUSE_BUTTON_LEFT) || IsMouseButtonReleased(MOUSE_BUTTON_LEFT) ||
        IsFileDropped() || GetTime() >= next_check) {
        a->backup = shot_file || backup_exists(NULL, 0);
        next_check = GetTime() + 1;
    }
    bool present = worker_present();
    if (present && !a->present && !worker_busy()) { read_player(a); a->read_retries = 0; }
    /* a read that failed without finding an unknown firmware (the player still starting after a restart, a
     * broken USB transfer) is tried again a few times, 3 s apart */
    static double retry_at;
    if (snapshot && a->device.connected && !a->device.firmware_ok && !a->device.firmware_unknown)
        retry_at = GetTime() + 3;
    if (snapshot && a->device.firmware_ok) a->read_retries = 0;
    if (retry_at > 0 && GetTime() >= retry_at && present && !worker_busy()) {
        retry_at = 0;
        if (a->read_retries < 5 && a->device.connected && !a->device.firmware_ok && !a->device.firmware_unknown) {
            a->read_retries++;
            worker_log("Reading the player again...");
            read_player(a);
        }
    }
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
        if (a->busy || a->dialog != WINDOW_LANGUAGE) a->dialog = NONE; /* the language menu works without a backup */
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
    ui_heading(f, GLYPH_PLAYER, T("USB connection"));
    Rectangle model = ui_row(f, 80);
    ui_box(model, P.panel);
    ui_text("FiiO M3 Pro", model.x+PAD, model.y+GAP, SECTION, P.ink, false);
    const char *state = !a->device.connected ? T("Connect by USB with ADB enabled.")
                      : !a->device.firmware_ok ? firmware_text(a)
                      : a->device.table_factory ? T("FW1.1.1  /  Factory code pages") : T("FW1.1.1  /  Modified code pages");
    ui_wrap(state, model.x+PAD, model.y+40, model.width-116, CAPTION,
            a->device.connected && a->device.firmware_unknown ? P.danger : P.muted, false);
    usb_art((Rectangle){model.x+model.width-88, model.y+19, 72, 42}, a->device.connected);
    Rectangle buttons = ui_row(f, CONTROL);
    if (ui_button(ui_part(buttons, 0, 2), T("Read player"), PRIMARY)) read_player(a);
    if (ui_button(ui_part(buttons, 1, 2), T("Full backup (zip)"), SECONDARY)) worker_start(JOB_BACKUP, NULL);
    ui_enable(unlocked);
    ui_copy(f, a->backup ? T("Full backup and player copies are in m3pfix-data\\backups.")
                        : T("Full backup required: press \"Full backup (zip)\". Until it exists, m3pfix changes nothing on the "
                          "player and the other controls stay locked."),
            CAPTION, a->backup ? P.muted : P.pending);
    if (a->device.connected && a->device.firmware_unknown) {
        if (ui_button(ui_row(f, CONTROL), T("Copy FW1.1.1 update to SD card"), SECONDARY)) worker_start(JOB_COPY_FW, NULL);
        ui_copy(f, T("Drop FiiO's M3Pro.zip here, then copy the update and install it on the player."), CAPTION, P.muted);
    }
}

/* Without a connection the Player page shows only what to do on the player. */
static void connect_help(Window *a, Flow *f)
{
    static const char *const STEPS[] = {
        N_("Connect the player to this PC with a USB data cable and switch it on."),
        N_("On the player open Settings, then System settings."),
        N_("Scroll to the end of the list and open About M3 Pro (the last row)."),
        N_("Tap the 3rd row - the SD card size, right under the firmware version (FW1.1.1) - 10 times quickly, "
        "less than half a second apart."),
        N_("The player shows ADB MODE. m3pfix then finds and reads the player by itself."),
    };
    ui_heading(f, GLYPH_PLAYER, a->present ? T("Player found, reading...") : T("Connect the player"));
    for (int i = 0; i < (int)(sizeof STEPS / sizeof STEPS[0]); i++) {
        char num[8];
        snprintf(num, sizeof num, "%d", i + 1);
        float x = f->x + PAD, w = f->w - 2*PAD - 40;
        float h = ui_text_height(T(STEPS[i]), w, BODY, false);
        if (ui_painting()) {
            DrawCircleV((Vector2){x + 14, f->y + 14}, 14, P.accent);
            ui_center((Rectangle){x, f->y, 28, 28}, num, CAPTION, P.ink, true);
        }
        ui_wrap(T(STEPS[i]), x + 40, f->y + 1, w, BODY, P.ink, false);
        f->y += fmaxf(28, h) + GAP + UNIT;
    }
    ui_copy(f, T("ADB switched on this way stays on until the player restarts. With Permanent ADB (Maintenance page) "
               "it is on after every start, and steps 2 to 4 are not needed."), CAPTION, P.muted);
    if (!a->backup)
        ui_copy(f, T("The first time, m3pfix asks you to make a full backup of the player before anything else; it takes about "
                   "a minute and a half."), CAPTION, P.pending);
    bool unlocked = ui_enabled();
    ui_enable(!a->busy && a->dialog == NONE);
    if (ui_button(ui_row(f, CONTROL), T("Read player"), SECONDARY)) read_player(a);
    ui_enable(unlocked);
}

static void factory_reset(Window *a, Flow *f);

static void maintenance(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_CLOCK, T("System settings"));
    bool allowed = ui_enabled();
    ui_enable(allowed && a->device.connected);
    char adb_detail[600];
    snprintf(adb_detail, sizeof adb_detail, "%s", T("Keep USB debugging available after a restart."));
    if (a->device.connected && a->device.adb_permanent)
        snprintf(adb_detail, sizeof adb_detail, T("%s Boot script MD5: %s%s."),
                 a->device.adb_outdated ? T("On, with a different boot script: switch it off and on to replace it.")
                                        : T("Keep USB debugging available after a restart."),
                 a->device.adb_md5[0] ? a->device.adb_md5 : T("unknown"),
                 a->device.adb_outdated ? T(" (different)") : T(" (current)"));
    if (ui_switch_row(f, T("Permanent ADB"), adb_detail, NULL,
                      a->device.adb_permanent, &a->adb_switch, false))
        a->dialog = ADB;
    ui_enable(allowed);
    {
        int m = MOD_ADB_MS;
        bool changed = a->device.firmware_ok && a->edit.mod_on[m] != a->device.mod_on[m];
        if (ui_switch_row(f, T(MODS[m].title), T("File transfer (mass storage) keeps ADB on, so m3pfix reaches the player "
                          "in that mode too. Takes effect with 'Write to player'."),
                          NULL, a->edit.mod_on[m], &a->switches[m], changed))
            a->edit.mod_on[m] = !a->edit.mod_on[m];
    }
    ui_enable(allowed && a->device.connected);
    time_t now = time(NULL);
    struct tm *local = localtime(&now);
    char pc_time[8] = "";
    if (local) strftime(pc_time, sizeof pc_time, "%H:%M", local);
    char detail[600];
    snprintf(detail, sizeof detail, "%s", T("Use this computer's local date and time."));
    if (a->device.connected && a->device.clock_known) {
        /* the player's wall clock is UTC (no time zone on the device); it runs on from the moment it was read */
        time_t dev = (time_t)(a->device.clock_epoch + ((long long)now - a->device.clock_read_at));
        struct tm *d = gmtime(&dev);
        char dt[24] = "";
        if (d) strftime(dt, sizeof dt, "%Y-%m-%d %H:%M", d);
        snprintf(detail, sizeof detail, T("Use this computer's local date and time. The M3 Pro's clock: %s."), dt);
    }
    if (ui_action_row(f, T("Set clock from PC"), detail, pc_time, false))
        worker_start(JOB_SET_CLOCK, NULL);
    ui_enable(allowed);
    factory_reset(a, f);
    if (ui_action_row(f, T("Restart player"), NULL, NULL, true)) {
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
        snprintf(a->settings_note, sizeof a->settings_note, T("Saved as %s in %s"), name, folder);
        snprintf(msg, sizeof msg, "Settings saved to %s.", path);
    } else if (!save && settings_load(&w, path, err, sizeof err)) {
        a->edit = w;
        snprintf(a->settings_note, sizeof a->settings_note, T("Loaded %s from %s. Press 'Write to player' to use it."),
                 name, folder);
        snprintf(msg, sizeof msg, "Settings loaded from %s; nothing written yet.", path);
    } else {
        snprintf(a->settings_note, sizeof a->settings_note, T("%s failed: %s"), save ? T("Saving") : T("Loading"), err);
        snprintf(msg, sizeof msg, "ERROR: %s", err);
    }
    a->settings_failed = !strncmp(msg, "ERROR", 5);
    snprintf(a->settings_path, sizeof a->settings_path, "%s", path);
    worker_log(msg);
}

/* the factory state of everything m3pfix writes into the player program, then the write's review */
static void factory_reset(Window *a, Flow *f)
{
    if (ui_action_row(f, T("Factory reset (everything)"),
                      T("Reset fixes, features, scrolling text, touch limits, home order, EQ and code pages, then review the write. Permanent ADB is kept."),
                      NULL, true)) {
        factory(&a->edit);
        a->want_write = true;
    }
}

static void saved(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_SLIDERS, T("My settings"));
    ui_copy(f, T("Code pages, switches, touch limits and home order in a small text file. After loading, "
               "'Write to player' puts them on the player."), CAPTION, P.muted);
    Rectangle row = ui_row(f, CONTROL);
    if (ui_button(ui_part(row, 0, 2), T("Save as..."), SECONDARY)) settings_file(a, true);
    if (ui_button(ui_part(row, 1, 2), T("Load..."), SECONDARY)) settings_file(a, false);
    if (a->settings_note[0])
        ui_copy(f, a->settings_note, CAPTION, a->settings_failed ? P.danger : P.home);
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
    ui_heading(f, GLYPH_LOG, a->page == LOG ? T("Activity log") : T("Latest activity"));
    logs(f, a->page == LOG ? worker_log_count() : 3);
}

static void mod_rows(Window *a, Flow *f, const int *order, int count)
{
    for (int k = 0; k < count; k++) {
        int i = order[k];
        const Mod *m = &MODS[i];
        char detail[3000];
        bool older = a->device.firmware_ok && a->device.mod_old[i];
        snprintf(detail, sizeof detail, "%s%s%s", older ? T("An older version is on the player; 'Write to player' updates it. ") : "",
                 "", T(m->desc));
        bool changed = a->device.firmware_ok && (a->edit.mod_on[i] != a->device.mod_on[i] || (older && a->edit.mod_on[i]));
        if (ui_switch_row(f, T(m->title), detail, NULL, a->edit.mod_on[i], &a->switches[i], changed))
            a->edit.mod_on[i] = !a->edit.mod_on[i];
    }
}

static void mods(Window *a, Flow *f)
{
    bool feature = a->page == FEATURES;
    ui_heading(f, feature ? GLYPH_FEATURE : GLYPH_FIX, feature ? T("Feature switches") : T("Bug fix switches"));
    const int *order = feature ? FEATURE_ORDER : FIX_ORDER;
    int count = feature ? (int)(sizeof FEATURE_ORDER / sizeof *FEATURE_ORDER) : (int)(sizeof FIX_ORDER / sizeof *FIX_ORDER);
    if (ui_button(ui_row(f, CONTROL), T("Switch all on"), SECONDARY))
        for (int k = 0; k < count; k++) a->edit.mod_on[order[k]] = true;
    mod_rows(a, f, order, count);
}

/* The Slider block: the letter bar (its highlight, F8 and F10 under it) and the position slider.  F9 carries all of
 * it: on while anything differs from the stock look (no letter bar, the highlight, the slider); its words say which. */
static void slider_set(PatchWanted *w, bool bar, bool hl, bool slider)
{
    bool f9 = !bar || hl || slider;
    if (f9 && !w->mod_on[MOD_BARMARKS] && !w->hold) w->hold = HOLD_DEFAULT;
    w->mod_on[MOD_BARMARKS] = f9;
    w->bar_off = f9 && !bar;
    w->barhl_off = f9 && !hl;
    w->slider_off = f9 && !slider;
}

static void sliders(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_SLIDERS, T("Letter bar and slider"));
    PatchWanted *w = &a->edit;
    const PlayerState *d = &a->device;
    bool known = d->firmware_ok, f9 = w->mod_on[MOD_BARMARKS], df9 = d->mod_on[MOD_BARMARKS];
    bool bar = !(f9 && w->bar_off), hl = f9 && !w->barhl_off, sl = f9 && !w->slider_off;
    bool dbar = !(df9 && d->bar_off), dhl = df9 && !d->barhl_off, dsl = df9 && !d->slider_off;
    if (ui_switch_row(f, T("Letter bar"),
                      T("The strip of letters at the right edge of the album, artist, genre and song lists and of the file "
                        "browser while they scroll; a drag on it jumps to a letter. Off: no strip, the right edge scrolls "
                        "the list like the rest of it, and the file names reach closer to the right edge."),
                      NULL, bar, &a->bar_sw, known && bar != dbar))
        slider_set(w, !bar, hl, sl);
    bool allowed = ui_enabled();
    ui_enable(allowed && bar);
    if (ui_switch_row(f, T("Highlight the letters on screen"),
                      T("On the letter bar, a green box from the letter of the first item on screen to the letter of the last."),
                      NULL, hl, &a->barhl_sw, known && bar && dbar && hl != dhl))
        slider_set(w, bar, !hl, sl);
    mod_rows(a, f, LETTERBAR_ORDER, (int)(sizeof LETTERBAR_ORDER / sizeof *LETTERBAR_ORDER));
    ui_enable(allowed);
    if (ui_switch_row(f, T("Position slider"),
                      T("A thin green bar at the very right edge while a list scrolls: where it sits shows where the view is "
                        "in the list, its length how much of the list is on the screen."),
                      NULL, sl, &a->slider_sw, known && sl != dsl))
        slider_set(w, bar, hl, !sl);
    /* how long both stay after the list stops */
    ui_enable(allowed && w->mod_on[MOD_BARMARKS]);
    {
        int i = 0, dir;
        int cur = w->mod_on[MOD_BARMARKS] ? w->hold : 0;
        while (i < HOLD_CHOICE_COUNT - 1 && HOLD_CHOICES[i] != cur) i++;
        char buf[40];
        const char *name = buf;
        if (HOLD_CHOICES[i] == 0) name = T("The player's setting");
        else if (HOLD_CHOICES[i] == HOLD_ALWAYS) name = T("Always");
        else if (HOLD_CHOICES[i] % 10) snprintf(buf, sizeof buf, T("%d.%d s"), HOLD_CHOICES[i] / 10, HOLD_CHOICES[i] % 10);
        else snprintf(buf, sizeof buf, T("%d s"), HOLD_CHOICES[i] / 10);
        int dcur = df9 ? d->hold : 0;
        if (choice_row(f, T("Stays after scrolling"), name, known && w->mod_on[MOD_BARMARKS] && cur != dcur, &dir))
            w->hold = HOLD_CHOICES[(i + dir + HOLD_CHOICE_COUNT) % HOLD_CHOICE_COUNT];
    }
    ui_copy(f, T("How long the letter bar and the slider stay on the screen after the list stops. The player's setting: "
                 "they go at the end of a swipe and at every new touch. Always: they are always there."), CAPTION, P.muted);
    ui_enable(allowed);
}

/* F24: which texts scroll when they do not fit; one switch per place, and all on at once. */
static void scrolling(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_FEATURE, T("Scrolling text"));
    ui_copy(f, T("A line that does not fit shows its start for 3 s, then slides slowly to its end, waits a moment there "
                 "and slides back. Choose where."), CAPTION, P.muted);
    if (ui_button(ui_row(f, CONTROL), T("Switch all on"), SECONDARY)) a->edit.marquee = MARQUEE_ALL;
    for (int i = 0; i < MARQUEE_PARTS; i++) {
        int bit = MARQUEE[i].bit;
        bool changed = a->device.firmware_ok && ((a->edit.marquee ^ a->device.marquee) & bit);
        if (ui_switch_row(f, T(MARQUEE[i].title), T(MARQUEE[i].desc), NULL, (a->edit.marquee & bit) != 0,
                          &a->marquee_sw[i], changed))
            a->edit.marquee ^= bit;
    }
}

/* a row with a title on the left and a "< value >" choice on the right */
static bool choice_row(Flow *f, const char *title, const char *value, bool changed, int *dir)
{
    float width = f->w-2*PAD, steps = 2*LIST_ROW+190, title_w = width-steps-GAP;
    float title_h = ui_text_height(title, title_w, BODY, false), h = fmaxf(LIST_ROW, title_h);
    Rectangle row = {f->x, f->y, f->w, h+2*PAD};
    ui_box(row, P.panel);
    ui_wrap(title, row.x+PAD, row.y+PAD+(h-title_h)/2, title_w, BODY, ui_enabled() ? P.ink : P.disabled, false);
    if (changed) ui_mark(row.x+PAD-GAP, row.y+PAD+h/2);
    /* left and right arrows, as high as the row (a choice from a list, not a number) */
    Rectangle r0 = {row.x+PAD+width-steps, row.y+PAD+(h-LIST_ROW)/2, steps, LIST_ROW};
    float k = r0.height;
    *dir = 0;
    if (ui_button((Rectangle){r0.x, r0.y, k, k}, "<", SECONDARY)) *dir = -1;
    if (ui_button((Rectangle){r0.x+r0.width-k, r0.y, k, k}, ">", SECONDARY)) *dir = 1;
    ui_center((Rectangle){r0.x+k, r0.y, r0.width-2*k, k}, value, CAPTION, ui_enabled() ? P.value : P.disabled, false);
    bool r = *dir != 0;
    f->y += row.height+UNIT;
    return r;
}

/* the code of the language the player shows its menus in (for "Match the player's language") */
static const char *player_language(const Window *a)
{
    const PlayerState *s = &a->device;
    static LangSlots fac;
    slots_factory(fac);
    if (!s->language_known || s->language < 0 || s->language >= SLOT_COUNT) return "en";
    return s->lang_slots_known ? s->lang_slots[s->language] : fac[s->language];
}

/* F26 and the lock screen's own options: one block on the Features page */
static void lock_screen(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_CLOCK, T("Lock screen"));
    bool known = a->device.firmware_ok, allowed = ui_enabled();
    int *m = &a->edit.lockui, o = a->device.lockui;
    if (ui_switch_row(f, T("The playing song"), T("The song's title and artist on the lock screen while music plays."),
                      NULL, !(*m & LOCKUI_NO_SONG), &a->lock_sw[0], known && ((*m ^ o) & LOCKUI_NO_SONG)))
        *m ^= LOCKUI_NO_SONG;
    ui_enable(allowed && !(*m & LOCKUI_NO_SONG));
    if (ui_switch_row(f, T("Play/pause and skip buttons"), T("Under the song on the lock screen. Off: the panel shows only the song, and the swipe that unlocks works anywhere."),
                      NULL, !(*m & LOCKUI_NO_BUTTONS), &a->lock_sw[1], known && ((*m ^ o) & LOCKUI_NO_BUTTONS)))
        *m ^= LOCKUI_NO_BUTTONS;
    ui_enable(allowed);
    mod_rows(a, f, (const int[]){MOD_LOCKROW}, 1);
    ui_copy(f, T("The home screen editor can also place a Lock screen icon."), CAPTION, P.muted);
}

/* F25: the date and time formats of the status bar and the lock screen */
static void date_time(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_CLOCK, T("Date and time"));
    ui_copy(f, T("The status bar clock and the clock faces of the lock screen; the date shows on the lock screen."),
            CAPTION, P.muted);
    DtFormat *d = &a->edit.dt;
    const DtFormat *o = &a->device.dt;
    bool known = a->device.firmware_ok, allowed = ui_enabled();
    if (ui_switch_row(f, T("Own date and time format"), T("Off: the player's own formats."), NULL, d->on,
                      &a->dt_sw[0], known && d->on != o->on)) {
        if (d->on) d->on = false;
        else dt_for_language(d, player_language(a));
    }
    char label[200];
    const SlotLanguage *pl = slot_language(player_language(a));
    snprintf(label, sizeof label, T("Match the player's language (%s)"), pl ? pl->native : player_language(a));
    if (ui_button(ui_row(f, CONTROL), label, SECONDARY)) dt_for_language(d, player_language(a));
    ui_enable(allowed && d->on);
    int dir;
    const char *date = d->date < 0 ? T("Each clock face's own") : DT_DATE_NAMES[d->date];
    if (choice_row(f, T("Date"), date, known && o->on && d->date != o->date, &dir))
        d->date = (d->date + 1 + dir + DT_DATES + 1) % (DT_DATES + 1) - 1;
    static const char *const HOURS[3] = {N_("The player's 24-hour setting"), N_("24 h"), N_("12 h")};
    if (choice_row(f, T("Clock"), T(HOURS[d->hours]), known && o->on && d->hours != o->hours, &dir))
        d->hours = (d->hours + dir + 3) % 3;
    ui_enable(allowed && d->on && d->date >= 0);
    if (ui_switch_row(f, T("Day of the week"), T("The player's own weekday name after the date."), NULL, d->weekday,
                      &a->dt_sw[1], known && o->on && d->weekday != o->weekday))
        d->weekday = !d->weekday;
    ui_enable(allowed && d->on && d->hours != DT_HOURS_24);
    if (ui_switch_row(f, T("AM/PM"), T("In 12 h mode; on the lock screen it moves to the date line when the time has seconds."),
                      NULL, d->ampm, &a->dt_sw[2], known && o->on && d->ampm != o->ampm)) {
        d->ampm = !d->ampm;
        snprintf(d->lang, sizeof d->lang, "%s", player_language(a));
    }
    ui_enable(allowed && d->on);
    if (ui_switch_row(f, T("Seconds on the lock screen"), T("The lock screen's clock shows the seconds."), NULL,
                      d->lock_sec, &a->dt_sw[3], known && o->on && d->lock_sec != o->lock_sec))
        d->lock_sec = !d->lock_sec;
    if (ui_switch_row(f, T("Seconds in the status bar"),
                      T("Uses more battery: the status bar is redrawn every second while the screen is on (the player's "
                        "own clock is redrawn every 5 seconds)."), NULL, d->bar_sec, &a->dt_sw[4],
                      known && o->on && d->bar_sec != o->bar_sec))
        d->bar_sec = !d->bar_sec;
    ui_enable(allowed);
    if (d->on) {
        char bar[64], lock[64], day[64], line[300];
        dt_sample_time(d, true, bar, sizeof bar);
        dt_sample_time(d, false, lock, sizeof lock);
        dt_sample_date(d, day, sizeof day);
        snprintf(line, sizeof line, T("Status bar: %s. Lock screen: %s, %s."), bar, lock,
                 day[0] ? day : T("each clock face's own date"));
        ui_copy(f, line, CAPTION, P.home);
    }
}

/* F30: the screen-off time, on battery and on the charger */
static const char *scroff_name(int v, char *buf, int n)
{
    if (v == 0) return T("The player's setting");
    if (v == SCROFF_NEVER) return T("Never");
    if (v < 60 || v % 60) snprintf(buf, n, T("%d s"), v);
    else if (v < 3600) snprintf(buf, n, T("%d min"), v / 60);
    else snprintf(buf, n, T("%d h"), v / 3600);
    return buf;
}

static void screen_off(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_CLOCK, T("Screen off"));
    ui_copy(f, T("How long the screen stays on without a touch or a key. \"The player's setting\" is the Backlight time "
                 "of the player's own settings (30 s to 2 min); the player checks every 5 seconds. On the charger: "
                 "while a charger or a computer powers the player."), CAPTION, P.muted);
    static const char *const ROW[2] = {N_("On battery"), N_("On the charger")};
    bool known = a->device.firmware_ok;
    for (int k = 0; k < 2; k++) {
        int i = 0, dir;
        while (i < SCROFF_CHOICE_COUNT - 1 && SCROFF_CHOICES[i] != a->edit.scroff[k]) i++;
        char buf[40];
        if (choice_row(f, T(ROW[k]), scroff_name(SCROFF_CHOICES[i], buf, sizeof buf),
                       known && a->edit.scroff[k] != a->device.scroff[k], &dir))
            a->edit.scroff[k] = SCROFF_CHOICES[(i + dir + SCROFF_CHOICE_COUNT) % SCROFF_CHOICE_COUNT];
    }
    if (a->edit.scroff[0] == SCROFF_NEVER)
        ui_copy(f, T("Never on battery: the screen stays on until the power key turns it off, which drains the battery."),
                CAPTION, P.pending);
}

/* The optional features, at the bottom of the Features page, under a warning. */
static void optional_mods(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_FEATURE, T("Not recommended features"));
    ui_copy(f, T("These change how the player works in ways most owners do not want. They are not recommended for "
                 "general use: switch one on only if you know you need it."), CAPTION, P.pending);
    mod_rows(a, f, OPTIONAL_ORDER, (int)(sizeof OPTIONAL_ORDER / sizeof *OPTIONAL_ORDER));
}


static void touch_limits(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_SLIDERS, T("Touch limits"));
    for (int i=0; i<TOUCH_COUNT; i++) {
        char desc[1200], value[24];
        snprintf(desc, sizeof desc, T("%s Factory %d%s%s."), T(TOUCH[i].desc), TOUCH[i].factory, *TOUCH[i].unit ? " " : "",
                 TOUCH[i].unit);
        float width = f->w-2*PAD, steps = 2*LIST_ROW+64; /* the EQ editor's steppers: square, LIST_ROW high */
        float title_width = width-steps-GAP;
        float title_h = ui_text_height(T(TOUCH[i].title), title_width, BODY, false);
        float upper_h = fmaxf(LIST_ROW, title_h);
        float height = 2*PAD+upper_h+GAP+ui_text_height(desc,width,CAPTION,false);
        Rectangle row = {f->x, f->y, f->w, height};
        ui_box(row, P.panel);
        float x = row.x+PAD, y = row.y+PAD, right = x+width;
        ui_wrap(T(TOUCH[i].title), x, y+(upper_h-title_h)/2, title_width, BODY, P.ink, false);
        if (a->device.firmware_ok && a->edit.touch[i] != a->device.touch[i])
            ui_mark(x-GAP, y+upper_h/2);
        snprintf(value, sizeof value, "%d%s%s", a->edit.touch[i], *TOUCH[i].unit ? " " : "", TOUCH[i].unit);
        int dir;
        if (stepper((Rectangle){right-steps, y+(upper_h-LIST_ROW)/2, steps, LIST_ROW}, value, &dir)) {
            int v = a->edit.touch[i] + dir;
            if (v >= TOUCH[i].min && v <= TOUCH[i].max) a->edit.touch[i] = v;
        }
        ui_wrap(desc, x, y+upper_h+GAP, width, CAPTION, P.muted, false);
        f->y += height+UNIT;
    }
    if (ui_button(ui_row(f, CONTROL), T("Factory values"), SECONDARY)) touch_factory(a->edit.touch);
}

static void player_font(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_FONT, T("Player font"));
    const char *now = !a->device.connected ? T("Read the player to see its font.")
                    : !a->device.font_custom ? T("Factory font (Microsoft YaHei, all languages).")
                    : a->device.font_trial ? T("Custom font on trial, confirmed after a minute of use.") : T("Custom font installed.");
    ui_copy(f, now, BODY, P.ink);
    ui_copy(f, T("Drop a .ttf or .otf file onto the window to use it for all text on the player."), CAPTION, P.muted);
    if (ui_button(ui_row(f, CONTROL), T("Factory reset"), DANGER)) {
        if (a->device.connected) a->dialog = RESTORE;
        else worker_log("Read the player first.");
    }
}

static void home_screen(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_HOME, T("Home screen"));
    ui_copy(f, T("Drag icons to swap places. Empty slots stay where you leave them. Settings always stays on the home screen."), CAPTION, P.muted);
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
            ui_text(id ? T(HOME_ITEM_NAMES[id]) : T("Empty"), r.x+GAP,r.y+12,BODY, ui_enabled() && id ? P.ink : P.disabled,false);
            if (a->device.firmware_ok && id != a->device.home_order[s]) ui_mark(r.x+GAP,r.y+6);
            bool removable = id && id != HOME_SETTINGS_ID;
            if (removable) {
                ui_center(hide, T("Hide"), CAPTION, ui_enabled() ? P.accent : P.disabled, true);
                if (a->drag < 0 && ui_click(hide)) order[s] = 0;
            }
            if (pressed && ui_hover(r) && id && !(removable && ui_hover(hide))) a->drag = s;
        }
    }
    int hidden[HOME_ITEMS], count = 0;
    for (int id=1; id<=HOME_ITEMS; id++) if (!memchr(order,id,HOME_SLOTS)) hidden[count++] = id;
    ui_copy(f, count ? T("Hidden icons. Drag onto a slot, or click to fill the first empty slot.") : T("No hidden icons."), CAPTION, P.muted);
    for (int i=0; i<count; i+=2) {
        Rectangle row = ui_row(f, CONTROL);
        for (int j=0; j<2 && i+j<count; j++) {
            Rectangle r = ui_part(row,j,2);
            int id = hidden[i+j];
            ui_box(r, ui_hover(r) ? P.hover : P.well);
            ui_center(r, T(HOME_ITEM_NAMES[id]), BODY, P.muted, false);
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
    if (ui_button(ui_row(f, CONTROL), T("Factory order"), SECONDARY)) home_factory(order);
}

/* Compact list rows, at desktop density (the player's lists). */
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
    if (source == LANG_ORDER) a->slot_sel = index;
}

/* One encoding, drawn the same in the pool and in the fallback order: the name, then what it covers. */
static void encoding_tile(Rectangle r, const char *name, bool lit)
{
    bool valid = cs_name_valid(name);
    const char *desc = valid ? T(cs_describe(name)) : T("Unknown encoding");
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
    ui_heading(f, GLYPH_SLIDERS, T("Code page editor"));
    ui_copy(f, T("Drag an encoding from the left onto a row to replace it, or select a row and click an arrow. "
               "Drag a row on the right to reorder."), CAPTION, P.muted);
    Rectangle head = ui_row(f, LIST_ROW);
    Rectangle left = ui_part(head,0,2), right = ui_part(head,1,2);
    char order[160];
    snprintf(order,sizeof order,T("Fallback order  /  Row %02d"),a->selected+1);
    ui_text(T("Available encodings"),left.x+GAP,left.y+GAP,CAPTION,P.ink,true);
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
    if (ui_button(ui_part(actions,0,2),T("Move up"),SECONDARY) && a->selected > 0)
        move_encoding(a,a->selected,a->selected-1);
    if (ui_button(ui_part(actions,1,2),T("Move down"),SECONDARY) && a->selected < CS_SLOTS-1)
        move_encoding(a,a->selected,a->selected+1);
    Rectangle undo = ui_row(f,CONTROL);
    if (ui_button(ui_part(undo,0,2),T("Undo my changes"),SECONDARY) && a->device.firmware_ok) {
        memcpy(a->edit.table,a->device.device_table,sizeof a->edit.table);
    }
    if (ui_button(ui_part(undo,1,2),T("Factory order"),SECONDARY)) cs_factory(a->edit.table);
    f->y += GAP;
    ui_copy(f, T("Old ID3v1 and ANSI ID3v2 tags need a code page to display their letters. Unicode tags always show correctly."), CAPTION, P.muted);
    ui_copy(f, T("The player uses the first encoding that reads the whole title. The factory list starts with Chinese and contains only Asian encodings."), CAPTION, P.muted);
    ui_copy(f, T("Put the encodings of your language first, then write to the player. European encodings accept almost any text, so old Chinese, Japanese or Korean tags may then display incorrectly. 'Factory order' restores the original order."), CAPTION, P.muted);
}

/* F23: the player's language list, edited like the code pages: the languages on the left go into a place on the right
 * (drag one onto a place, or select a place and click the language's arrow), and the places are reordered with the
 * buttons or by dragging. English and the Chinese, Japanese and Korean places keep their language (language.h); the
 * other six places take the movable languages in any order. */
static char slot_group(int slot)
{
    return slot_fixed(slot) ? 'e' : 'o';
}

/* the next place of the same group above (dir -1) or below (dir 1), or -1 */
static int slot_neighbour(int slot, int dir)
{
    if (slot_group(slot) == 'e') return -1;
    for (int t = slot + dir; t >= 0 && t < SLOT_COUNT; t += dir)
        if (slot_group(t) == slot_group(slot)) return t;
    return -1;
}

/* move a place's language to another place of its group; the ones between shift by one place of the group */
static void move_slot(Window *a, int from, int to)
{
    if (from == to || slot_group(from) != slot_group(to) || slot_group(from) == 'e') return;
    char saved[8];
    memcpy(saved, a->slots[from], sizeof saved);
    int dir = to > from ? 1 : -1;
    for (int t = from; t != to;) {
        int u = slot_neighbour(t, dir);
        memcpy(a->slots[t], a->slots[u], sizeof saved);
        t = u;
    }
    memcpy(a->slots[to], saved, sizeof saved);
    a->slot_sel = to;
}

/* put a language into a place; if it is in another place already, the two swap */
static void put_language(Window *a, int slot, int lang)
{
    const char *code = SLOT_LANGUAGES[lang].code;
    if (!slot_allows(slot, code)) return;
    for (int t = 0; t < SLOT_COUNT; t++)
        if (t != slot && !strcmp(a->slots[t], code)) memcpy(a->slots[t], a->slots[slot], sizeof a->slots[t]);
    snprintf(a->slots[slot], sizeof a->slots[slot], "%s", code);
    a->slot_sel = slot;
}

/* reserve: room kept free at the right end (for the row's circle and note) */
static void lang_tile(Rectangle r, const SlotLanguage *l, bool lit, bool usable, float reserve)
{
    ui_box(r, lit || ui_hover(r) ? P.control : P.panel);
    float x = r.x+GAP, y = r.y+(LIST_ROW-CAPTION)/2, end = r.x+r.width-UNIT-reserve;
    const char *name = l ? T(l->name) : "?";
    ui_fit(name, x, y, end-x, CAPTION, ui_enabled() && usable ? P.ink : P.disabled, true);
    float dx = x+ui_width(name,CAPTION,true)+GAP;
    if (!l || !strcmp(l->native, name) || end-dx <= 18) return;
    /* the language's own name, in its own script: the window's font may not have its letters */
    ui_name_text_size(l->code, l->native, dx, y, CAPTION, P.muted);
}

static bool slots_differ(const Window *a)
{
    return a->device.lang_slots_known && !slots_equal((const char (*)[8])a->slots, (const char (*)[8])a->device.lang_slots);
}

/* the circle's language is to be written: it differs from the player's, or the player's could not be read */
static bool lang_differs(const Window *a)
{
    return a->language >= 0 && (!a->device.language_known || a->language != a->device.language);
}

static void player_slots(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_LANGUAGE, T("Player language"));
    bool allowed = ui_enabled();
    bool known = a->device.connected && a->device.firmware_ok && a->device.lang_slots_known;
    /* the edits stay while the player is not read (during and after a job); they are replaced only when the list
     * on the player changed (update_player) */
    if (known && !a->slots_loaded) { memcpy(a->slots, a->device.lang_slots, sizeof a->slots); a->slots_loaded = true; }
    if (known && a->device.language_known && a->language < 0) a->language = a->device.language;
    if (a->slot_sel < 0 || a->slot_sel >= SLOT_COUNT || slot_fixed(a->slot_sel)) a->slot_sel = 3;
    ui_copy(f, T("The player's Language menu always has 11 languages. Drag a language from the left onto a row to put it "
                 "there, or select a row and click an arrow; the language it replaces leaves the list. Drag a row, or "
                 "use the buttons, to change the order. English, Chinese, Japanese and Korean stay in their rows, "
                 "because the player treats those rows differently. Click a circle to choose the language the player "
                 "starts in. The player program does not change."),
            CAPTION, P.muted);
    ui_enable(allowed && known);
    Rectangle head = ui_row(f, LIST_ROW);
    Rectangle left = ui_part(head,0,2), right = ui_part(head,1,2);
    char order[160];
    snprintf(order, sizeof order, T("Language list  /  Row %02d"), a->slot_sel+1);
    ui_text(T("Available languages"), left.x+GAP, left.y+GAP, CAPTION, ui_enabled() ? P.ink : P.disabled, true);
    ui_text(order, right.x+UNIT, right.y+GAP, CAPTION, ui_enabled() ? P.ink : P.disabled, true);
    ui_line(left.x, head.y+LIST_ROW, left.width);
    ui_line(right.x, head.y+LIST_ROW, right.width);
    CodeDrag *d = &a->code_drag;
    /* left: the languages a place can take, scrolled in whole rows; the arrow puts one into the selected row */
    int movable[SLOT_LANGUAGE_COUNT], count = 0;
    for (int i = 0; i < SLOT_LANGUAGE_COUNT; i++)
        if (!slot_language_fixed(SLOT_LANGUAGES[i].code)) movable[count++] = i;
    Rectangle bounds = {left.x, f->y, left.width, SLOT_COUNT*ROW_STEP};
    if (!ui_painting()) a->measured_lang_pool = bounds;
    else {
        Scroll *ps = &a->lang_pool_scroll;
        bool input = ui_enabled() && (ui_hover(bounds) || ps->dragging) && d->source == CODE_IDLE;
        ui_scroll(ps, bounds, count*ROW_STEP, input);
    }
    int first = (int)roundf(a->lang_pool_scroll.offset/ROW_STEP);
    for (int n = 0; n < SLOT_COUNT && first+n < count; n++) {
        int i = movable[first+n];
        const SlotLanguage *l = &SLOT_LANGUAGES[i];
        Rectangle row = {left.x, f->y + n*ROW_STEP, left.width-PAD, LIST_ROW};
        Rectangle tile = {row.x, row.y, row.width-ROW_NUMBER, row.height};
        Rectangle arrow = {row.x+row.width-30, row.y+2, 28, LIST_ROW-4};
        bool fits = slot_allows(a->slot_sel, l->code);
        lang_tile(tile, l, d->source == LANG_POOL && d->index == i, fits, 0);
        arm_code_drag(a, LANG_POOL, i, tile);
        bool was = ui_enabled();
        ui_enable(was && fits && strcmp(a->slots[a->slot_sel], l->code));
        ui_box(arrow, ui_hover(arrow) ? P.hover : P.control);
        if (ui_painting()) {
            float cx = arrow.x+arrow.width/2, cy = arrow.y+arrow.height/2;
            Color ink = ui_enabled() ? P.ink : P.disabled;
            DrawLineEx((Vector2){cx-6,cy}, (Vector2){cx+6,cy}, 1.5f, ink);
            DrawLineEx((Vector2){cx+1,cy-5}, (Vector2){cx+6,cy}, 1.5f, ink);
            DrawLineEx((Vector2){cx+6,cy}, (Vector2){cx+1,cy+5}, 1.5f, ink);
        }
        if (ui_click(arrow)) put_language(a, a->slot_sel, i);
        ui_enable(was);
    }
    if (ui_painting()) ui_scrollbar(&a->lang_pool_scroll, bounds, count*ROW_STEP);
    /* right: the 11 places */
    for (int i = 0; i < SLOT_COUNT; i++) {
        Rectangle r = {right.x, f->y + i*ROW_STEP, right.width, LIST_ROW};
        const SlotLanguage *l = slot_language(a->slots[i]);
        bool selected = i == a->slot_sel;
        char num[8];
        snprintf(num, sizeof num, "%02d", i+1);
        ui_center((Rectangle){r.x, r.y, ROW_NUMBER, r.height}, num, CAPTION, selected ? P.value : P.muted, true);
        Rectangle tile = {r.x+ROW_NUMBER, r.y, r.width-ROW_NUMBER, r.height};
        float note = slot_fixed(i) ? fminf(90, ui_width(T("fixed"), CAPTION, false)+GAP) : 0;
        lang_tile(tile, l, selected, true, LIST_ROW+note);
        /* the circle, inside the row at its right end: the language the player starts in */
        Rectangle radio = {tile.x+tile.width-LIST_ROW, r.y, LIST_ROW, LIST_ROW};
        if (slot_fixed(i)) ui_fit(T("fixed"), radio.x-note, r.y+(LIST_ROW-CAPTION)/2, note, CAPTION, P.muted, false);
        bool active = a->language == i;
        if (ui_painting()) {
            Vector2 c = {radio.x+radio.width/2, radio.y+LIST_ROW/2};
            Color ring = !ui_enabled() ? P.disabled : active ? P.accent : ui_hover(radio) ? P.ink : P.muted;
            DrawRing(c, 7, 8.5f, 0, 360, 24, ring);
            if (active) DrawCircleV(c, 5, ui_enabled() ? P.accent : P.disabled);
        }
        if (a->device.language_known && active != (a->device.language == i) && known) ui_mark(radio.x+2, r.y+6);
        if (ui_click(radio)) a->language = i;
        if (a->device.lang_slots_known && strcmp(a->slots[i], a->device.lang_slots[i])) ui_mark(r.x+4, r.y+6);
        if (!slot_fixed(i)) arm_code_drag(a, LANG_ORDER, i, tile); /* a press selects the row, a drag moves it */
        bool drop = d->moved && ui_hover(r) &&
                    ((d->source == LANG_POOL && slot_allows(i, SLOT_LANGUAGES[d->index].code)) ||
                     (d->source == LANG_ORDER && d->index != i && !slot_fixed(i)));
        if (drop) {
            if (ui_painting()) DrawRectangleRoundedLinesEx(r, .35f, 6, 2, P.home);
            if (IsMouseButtonReleased(MOUSE_BUTTON_LEFT)) {
                if (d->source == LANG_POOL) put_language(a, i, d->index);
                else move_slot(a, d->index, i);
                d->source = CODE_IDLE;
            }
        }
    }
    f->y += SLOT_COUNT*ROW_STEP + GAP;
    Rectangle moves = ui_row(f, CONTROL);
    bool was = ui_enabled();
    int up = slot_neighbour(a->slot_sel, -1), down = slot_neighbour(a->slot_sel, 1);
    ui_enable(was && up >= 0);
    if (ui_button(ui_part(moves,0,2), T("Move up"), SECONDARY)) move_slot(a, a->slot_sel, up);
    ui_enable(was && down >= 0);
    if (ui_button(ui_part(moves,1,2), T("Move down"), SECONDARY)) move_slot(a, a->slot_sel, down);
    ui_enable(was);
    bool differs = known && (slots_differ(a) || lang_differs(a));
    char why[200];
    Rectangle row = ui_row(f, CONTROL);
    ui_enable(was && differs && slots_valid((const char (*)[8])a->slots, why, sizeof why));
    if (ui_button(ui_part(row, 0, 2), T("Set on the player"), PRIMARY)) a->dialog = SET_SLOTS;
    ui_enable(was);
    if (ui_button(ui_part(row, 1, 2), T("Factory list"), SECONDARY)) slots_factory(a->slots);
    ui_enable(allowed);
}

/* ---- F4: the EQ page ---- */

static const char *eq_display(const EqPreset *q)
{
    if (q->name[0]) return q->name;
    for (int k = 0; k < EQ_PRESETS; k++)
        if (!strcmp(q->key, EQ_KEYS[k])) return T(EQ_FACTORY_NAMES[k]);
    return q->key;
}

/* the ISO third-octave centre frequencies: the steps of a preset's band frequency */
static const float ISO_FREQ[] = {20, 25, 31.5f, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000,
                                 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000};

static float step_freq(float f, int dir)
{
    int n = (int)(sizeof ISO_FREQ / sizeof ISO_FREQ[0]);
    if (dir > 0) { for (int i = 0; i < n; i++) if (ISO_FREQ[i] > f * 1.001f) return ISO_FREQ[i]; return ISO_FREQ[n - 1]; }
    for (int i = n - 1; i >= 0; i--) if (ISO_FREQ[i] < f * 0.999f) return ISO_FREQ[i];
    return ISO_FREQ[0];
}

static void freq_text(char *out, int size, float f)
{
    if (f >= 1000) snprintf(out, size, "%g kHz", f / 1000);
    else snprintf(out, size, "%g Hz", f);
}

/* move a preset (curve and name) to another row of the presets; the ones between shift by one row */
static void move_eq(Window *a, int from, int to)
{
    if (from == to || from < 0 || to < 0 || from >= EQ_PRESETS || to >= EQ_PRESETS) return;
    EqPreset saved = a->edit.eq.preset[from];
    int dir = to > from ? 1 : -1;
    for (int t = from; t != to; t += dir) a->edit.eq.preset[t] = a->edit.eq.preset[t + dir];
    a->edit.eq.preset[to] = saved;
    a->eq_sel = to;
}

/* m3pfix-data\eq: the factory curves one by one (Rock.txt ... Metal.txt, and Flat.txt), always there to load into
 * any slot (written again when missing) */
static void factory_eq_files(void)
{
    char dir[560], path[640], err[300];
    pp_data_dir(dir, sizeof dir, "eq");
    EqSet e;
    eq_factory(&e);
    for (int p = 0; p <= EQ_PRESETS; p++) {
        EqItem it;
        memset(&it, 0, sizeof it);
        if (p < EQ_PRESETS) {
            snprintf(it.key, sizeof it.key, "%s", EQ_KEYS[p]);
            memcpy(it.freq, e.preset[p].freq, sizeof it.freq);
            memcpy(it.gain, e.preset[p].gain, sizeof it.gain);
        } else memcpy(it.freq, EQ_CUSTOM_FREQ, sizeof it.freq);
        snprintf(path, sizeof path, "%s\\%s.txt", dir, p < EQ_PRESETS ? EQ_FACTORY_NAMES[p] : "Flat");
        FILE *f = fopen(path, "r");
        if (f) { fclose(f); continue; }
        eq_item_save(&it, path, err, sizeof err);
    }
}

/* Save the selected EQ slot to a file, or load a file into it. */
static void eq_file(Window *a, bool save)
{
    char dir[560], path[640], err[300], msg[1100];
    pp_data_dir(dir, sizeof dir, "eq");
    int sel = a->eq_sel;
    bool preset = sel < EQ_PRESETS;
    EqItem it;
    memset(&it, 0, sizeof it);
    char title[EQ_NAME + 16];
    if (preset) {
        EqPreset *q = &a->edit.eq.preset[sel];
        snprintf(it.key, sizeof it.key, "%s", q->key);
        snprintf(it.name, sizeof it.name, "%s", q->name);
        memcpy(it.freq, q->freq, sizeof it.freq);
        memcpy(it.gain, q->gain, sizeof it.gain);
        snprintf(title, sizeof title, "%s", q->name[0] ? q->name : EQ_FACTORY_NAMES[0]);
        for (int k = 0; k < EQ_PRESETS && !q->name[0]; k++)
            if (!strcmp(q->key, EQ_KEYS[k])) snprintf(title, sizeof title, "%s", EQ_FACTORY_NAMES[k]);
    } else {
        memcpy(it.freq, EQ_CUSTOM_FREQ, sizeof it.freq);
        memcpy(it.gain, a->edit.eq.custom[sel - EQ_PRESETS], sizeof it.gain);
        snprintf(title, sizeof title, "Custom %d", sel - EQ_PRESETS + 1);
    }
    for (char *c = title; *c; c++)
        if (strchr("\\/:*?\"<>|", *c)) *c = '_';
    if (save && a->eq_path[0]) snprintf(path, sizeof path, "%.*s%s.txt",
                                        (int)(strrchr(a->eq_path, '\\') ? strrchr(a->eq_path, '\\') - a->eq_path + 1 : 0),
                                        a->eq_path, title);
    else if (save) snprintf(path, sizeof path, "%s\\%s.txt", dir, title);
    else snprintf(path, sizeof path, "%s", a->eq_path[0] ? a->eq_path : dir);
    if (!save && !a->eq_path[0]) snprintf(path, sizeof path, "%s\\Rock.txt", dir);
    if (!file_dialog(save, path, sizeof path)) return;
    const char *name = strrchr(path, '\\') ? strrchr(path, '\\') + 1 : path;
    char folder[640];
    snprintf(folder, sizeof folder, "%.*s", (int)(name - path - (name > path)), path);
    if (save && eq_item_save(&it, path, err, sizeof err)) {
        snprintf(a->eq_note, sizeof a->eq_note, T("Saved as %s in %s"), name, folder);
        snprintf(msg, sizeof msg, "EQ curve saved to %s.", path);
    } else if (!save && eq_item_load(&it, path, err, sizeof err)) {
        if (preset) {
            EqPreset *q = &a->edit.eq.preset[sel];
            memcpy(q->freq, it.freq, sizeof q->freq);
            memcpy(q->gain, it.gain, sizeof q->gain);
            if (a->device.eq_names_known) {
                /* the name comes along; a factory preset's key moves here, and the slot that had it takes this
                 * slot's old key, so that every key stays once */
                if (it.key[0] && strcmp(it.key, q->key)) {
                    for (int t = 0; t < EQ_PRESETS; t++)
                        if (t != sel && !strcmp(a->edit.eq.preset[t].key, it.key))
                            snprintf(a->edit.eq.preset[t].key, sizeof a->edit.eq.preset[t].key, "%s", q->key);
                    snprintf(q->key, sizeof q->key, "%s", it.key);
                }
                snprintf(q->name, sizeof q->name, "%s", it.name);
            }
        } else {
            /* a custom slot has fixed bands: another curve is taken at those frequencies */
            float *g = a->edit.eq.custom[sel - EQ_PRESETS];
            bool same = !memcmp(it.freq, EQ_CUSTOM_FREQ, sizeof it.freq);
            for (int b = 0; b < EQ_BANDS; b++) {
                float v = same ? it.gain[b] : eq_response(it.freq, it.gain, EQ_BANDS, EQ_CUSTOM_FREQ[b]);
                v = roundf(v * 2) / 2;
                g[b] = v < EQ_CUSTOM_MIN ? EQ_CUSTOM_MIN : v > EQ_GAIN_MAX ? EQ_GAIN_MAX : v;
            }
        }
        snprintf(a->eq_note, sizeof a->eq_note, T("Loaded %s from %s. Press 'Write to player' to use it."), name, folder);
        snprintf(msg, sizeof msg, "EQ curve loaded from %s; nothing written yet.", path);
    } else {
        snprintf(a->eq_note, sizeof a->eq_note, T("%s failed: %s"), save ? T("Saving") : T("Loading"), err);
        snprintf(msg, sizeof msg, "ERROR: %s", err);
    }
    a->eq_failed = !strncmp(msg, "ERROR", 5);
    snprintf(a->eq_path, sizeof a->eq_path, "%s", path);
    worker_log(msg);
}

static void eq_slots(Window *a, Flow *f)
{
    ui_heading(f, GLYPH_SLIDERS, T("EQ presets"));
    bool allowed = ui_enabled();
    bool known = a->device.firmware_ok;
    ui_copy(f, T("The player's EQ menu: seven presets and Custom 1-3. Select one to edit it on the right. Drag a preset, "
                 "or use the buttons, to change their order; Custom 1-3 stay at the end. 'Write to player' puts the "
                 "changes on the player."), CAPTION, P.muted);
    if (a->device.firmware_ok && !a->device.eq_names_known)
        ui_copy(f, T("The preset names could not be read from the player: names and order cannot be changed now."), CAPTION, P.danger);
    ui_enable(allowed && known);
    CodeDrag *d = &a->code_drag;
    for (int i = 0; i < EQ_PRESETS + EQ_CUSTOMS; i++) {
        Rectangle r = {f->x, f->y, f->w, LIST_ROW};
        f->y += LIST_ROW + 2;
        bool selected = i == a->eq_sel, preset = i < EQ_PRESETS;
        char num[8], label[80];
        snprintf(num, sizeof num, "%02d", i + 1);
        if (preset) snprintf(label, sizeof label, "%s", eq_display(&a->edit.eq.preset[i]));
        else snprintf(label, sizeof label, T("Custom %d"), i - EQ_PRESETS + 1);
        ui_center((Rectangle){r.x, r.y, ROW_NUMBER, r.height}, num, CAPTION, selected ? P.value : P.muted, true);
        Rectangle tile = {r.x + ROW_NUMBER, r.y, r.width - ROW_NUMBER, r.height};
        ui_box(tile, selected || ui_hover(tile) ? P.control : P.panel);
        ui_fit(label, tile.x + GAP, r.y + (LIST_ROW-CAPTION)/2, tile.width - 2*GAP - 110, CAPTION,
               ui_enabled() ? P.ink : P.disabled, true);
        /* a small picture of the curve at the right end */
        if (ui_painting()) {
            const float *fr = preset ? a->edit.eq.preset[i].freq : EQ_CUSTOM_FREQ;
            const float *gn = preset ? a->edit.eq.preset[i].gain : a->edit.eq.custom[i - EQ_PRESETS];
            Rectangle g = {tile.x + tile.width - 100, r.y + 6, 90, LIST_ROW - 12};
            Vector2 last = {0};
            for (int k = 0; k <= 30; k++) {
                float fq = 20 * powf(1000, k / 30.0f);
                float db = eq_response(fr, gn, EQ_BANDS, fq);
                Vector2 v = {g.x + g.width * k / 30, g.y + g.height/2 - db / 15 * g.height/2};
                if (v.y < g.y) v.y = g.y;
                if (v.y > g.y + g.height) v.y = g.y + g.height;
                if (k) DrawLineEx(last, v, 1.5f, ui_enabled() ? P.home : P.disabled);
                last = v;
            }
        }
        const EqPreset *pe = &a->edit.eq.preset[i], *pd = &a->device.eq.preset[i];
        bool changed = known && (preset ? memcmp(pe->freq, pd->freq, sizeof pe->freq) || memcmp(pe->gain, pd->gain, sizeof pe->gain) ||
                                          strcmp(pe->key, pd->key) || strcmp(pe->name, pd->name)
                                        : memcmp(a->edit.eq.custom[i - EQ_PRESETS], a->device.eq.custom[i - EQ_PRESETS],
                                                 sizeof a->edit.eq.custom[0]) != 0);
        if (changed) ui_mark(r.x + 4, r.y + 6);
        if (ui_hover(tile) && IsMouseButtonPressed(MOUSE_BUTTON_LEFT)) { a->eq_sel = i; a->eq_typing = false; }
        if (preset && a->device.eq_names_known) arm_code_drag(a, EQ_ORDER, i, tile);
        bool drop = preset && d->source == EQ_ORDER && d->moved && d->index != i && ui_hover(r);
        if (drop) {
            if (ui_painting()) DrawRectangleRoundedLinesEx(r, .35f, 6, 2, P.home);
            if (IsMouseButtonReleased(MOUSE_BUTTON_LEFT)) { move_eq(a, d->index, i); d->source = CODE_IDLE; }
        }
    }
    f->y += GAP;
    bool was = ui_enabled();
    bool movable = a->eq_sel < EQ_PRESETS && a->device.eq_names_known;
    Rectangle moves = ui_row(f, CONTROL);
    ui_enable(was && movable && a->eq_sel > 0);
    if (ui_button(ui_part(moves,0,2), T("Move up"), SECONDARY)) move_eq(a, a->eq_sel, a->eq_sel - 1);
    ui_enable(was && movable && a->eq_sel < EQ_PRESETS - 1);
    if (ui_button(ui_part(moves,1,2), T("Move down"), SECONDARY)) move_eq(a, a->eq_sel, a->eq_sel + 1);
    ui_enable(allowed);
    Rectangle files = ui_row(f, CONTROL);
    if (ui_button(ui_part(files,0,3), T("Save as..."), SECONDARY)) eq_file(a, true);
    if (ui_button(ui_part(files,1,3), T("Load..."), SECONDARY)) eq_file(a, false);
    ui_enable(allowed && known);
    if (ui_button(ui_part(files,2,3), T("Factory EQ"), SECONDARY)) {
        eq_factory(&a->edit.eq);
        a->eq_typing = false;
    }
    ui_enable(allowed);
    if (a->eq_note[0]) ui_copy(f, a->eq_note, CAPTION, a->eq_failed ? P.danger : P.home);
}

/* a one-line text field for a name: a click gives it the keyboard, Enter or a click elsewhere takes it away */
static void name_field(Window *a, Rectangle r, char *buf, int size, const char *placeholder)
{
    bool active = a->eq_typing;
    ui_box(r, active ? P.control : P.well);
    if (ui_painting() && active) DrawRectangleRoundedLinesEx(r, .25f, 6, 1.5f, P.home);
    if (ui_enabled() && IsMouseButtonPressed(MOUSE_BUTTON_LEFT)) a->eq_typing = ui_hover(r);
    if (active && ui_enabled()) {
        int c;
        while ((c = GetCharPressed()) > 0) {
            char u[8];
            int n = 0;
            const char *enc = CodepointToUTF8(c, &n);
            memcpy(u, enc, n);
            u[n] = 0;
            size_t len = strlen(buf);
            char next[64];
            snprintf(next, sizeof next, "%s%s", buf, u);
            if ((int)(len + n) < size && eq_name_valid(next)) memcpy(buf + len, u, n + 1);
        }
        if (IsKeyPressed(KEY_BACKSPACE) || IsKeyPressedRepeat(KEY_BACKSPACE)) {
            size_t len = strlen(buf);
            while (len && ((unsigned char)buf[len - 1] & 0xC0) == 0x80) len--;
            if (len) len--;
            buf[len] = 0;
        }
        if (IsKeyPressed(KEY_ENTER) || IsKeyPressed(KEY_ESCAPE)) a->eq_typing = false;
    }
    float ty = r.y + (r.height-BODY)/2;
    if (!buf[0] && !active && placeholder) ui_fit(placeholder, r.x + GAP, ty, r.width - 2*GAP, BODY, P.disabled, false);
    else ui_fit(buf, r.x + GAP, ty, r.width - 2*GAP, BODY, ui_enabled() ? P.ink : P.disabled, false);
    if (active && ui_painting() && fmod(GetTime(), 1.0) < 0.6) {
        float cx = r.x + GAP + ui_width(buf, BODY, false) + 1;
        DrawRectangleRec((Rectangle){cx, ty + 2, 2, BODY - 2}, P.ink);
    }
}

static bool stepper(Rectangle r, const char *value, int *dir)
{
    *dir = 0;
    float k = r.height; /* square buttons, as high as the row */
    Rectangle minus = {r.x, r.y, k, r.height}, plus = {r.x + r.width - k, r.y, k, r.height};
    if (ui_button(minus, "-", SECONDARY)) *dir = -1;
    if (ui_button(plus, "+", SECONDARY)) *dir = 1;
    ui_center((Rectangle){r.x + k, r.y, r.width - 2*k, r.height}, value, CAPTION, ui_enabled() ? P.value : P.disabled, false);
    return *dir != 0;
}

static void eq_editor(Window *a, Flow *f)
{
    bool preset = a->eq_sel < EQ_PRESETS;
    char title[80];
    if (preset) snprintf(title, sizeof title, "%s", eq_display(&a->edit.eq.preset[a->eq_sel]));
    else snprintf(title, sizeof title, T("Custom %d"), a->eq_sel - EQ_PRESETS + 1);
    ui_heading(f, GLYPH_SLIDERS, title);
    bool allowed = ui_enabled();
    ui_enable(allowed && a->device.firmware_ok);
    float *fr = preset ? a->edit.eq.preset[a->eq_sel].freq : (float *)EQ_CUSTOM_FREQ;
    float *gn = preset ? a->edit.eq.preset[a->eq_sel].gain : a->edit.eq.custom[a->eq_sel - EQ_PRESETS];
    if (preset) {
        EqPreset *q = &a->edit.eq.preset[a->eq_sel];
        ui_copy(f, T("Name (empty: the factory name, in every language of the player):"), CAPTION, P.muted);
        bool was = ui_enabled();
        ui_enable(was && a->device.eq_names_known);
        char factory_name[EQ_NAME + 8];
        EqPreset plain = *q;
        plain.name[0] = 0;
        snprintf(factory_name, sizeof factory_name, "%s", eq_display(&plain));
        name_field(a, ui_row(f, CONTROL), q->name, sizeof q->name, factory_name);
        ui_enable(was);
    }
    /* the curve: 20 Hz - 20 kHz, -15 .. +15 dB */
    Rectangle g = ui_row(f, 140);
    ui_box(g, P.well);
    if (ui_painting()) {
        Rectangle in = {g.x + 36, g.y + 8, g.width - 44, g.height - 24};
        for (int db = -12; db <= 12; db += 6) {
            float y = in.y + in.height/2 - db / 15.0f * in.height/2;
            DrawRectangleRec((Rectangle){in.x, y, in.width, 1}, db ? P.control : P.edge);
            char t[8];
            snprintf(t, sizeof t, "%+d", db);
            ui_text(db ? t : "0", g.x + 4, y - CAPTION/2, CAPTION, P.muted, false);
        }
        const float marks[] = {100, 1000, 10000};
        const char *mark_text[] = {"100", "1k", "10k"};
        for (int k = 0; k < 3; k++) {
            float x = in.x + in.width * log10f(marks[k] / 20) / 3;
            DrawRectangleRec((Rectangle){x, in.y, 1, in.height}, P.control);
            ui_text(mark_text[k], x - 8, in.y + in.height + 1, CAPTION, P.muted, false);
        }
        Vector2 last = {0};
        for (int k = 0; k <= 200; k++) {
            float fq = 20 * powf(1000, k / 200.0f);
            float db = eq_response(fr, gn, EQ_BANDS, fq);
            Vector2 v = {in.x + in.width * k / 200, in.y + in.height/2 - db / 15 * in.height/2};
            if (v.y < in.y) v.y = in.y;
            if (v.y > in.y + in.height) v.y = in.y + in.height;
            if (k) DrawLineEx(last, v, 2, ui_enabled() ? P.home : P.disabled);
            last = v;
        }
        /* the band points: drag one with the mouse (a preset's sideways for its frequency, up and down for its gain;
         * a custom slot's only up and down) */
        Vector2 mp = GetMousePosition();
        if (!IsMouseButtonDown(MOUSE_BUTTON_LEFT) || !ui_enabled()) a->eq_node = -1;
        for (int b = 0; b < EQ_BANDS; b++) {
            float x = in.x + in.width * log10f(fr[b] / 20) / 3;
            float y = in.y + in.height/2 - gn[b] / 15 * in.height/2;
            bool near = ui_hover(g) && fabsf(mp.x - x) <= 10 && fabsf(mp.y - y) <= 10;
            if (near && IsMouseButtonPressed(MOUSE_BUTTON_LEFT) && a->eq_node < 0) a->eq_node = b;
            bool hot = a->eq_node == b || (near && a->eq_node < 0);
            DrawCircleV((Vector2){x, y}, hot ? 7 : 4, ui_enabled() ? (hot ? P.home : P.accent) : P.disabled);
        }
        if (a->eq_node >= 0 && a->eq_node < EQ_BANDS) {
            int b = a->eq_node;
            float db = (in.y + in.height/2 - mp.y) / (in.height/2) * 15;
            float lo = preset ? EQ_GAIN_MIN : EQ_CUSTOM_MIN;
            db = roundf(db * 2) / 2;
            gn[b] = db < lo ? lo : db > EQ_GAIN_MAX ? EQ_GAIN_MAX : db;
            if (preset) {
                float t = (mp.x - in.x) / in.width;
                t = t < 0 ? 0 : t > 1 ? 1 : t;
                float fq = 20 * powf(1000, t);
                float unit = powf(10, floorf(log10f(fq)) - 2); /* three significant digits */
                fq = roundf(fq / unit) * unit;
                fr[b] = fq < EQ_FREQ_MIN ? EQ_FREQ_MIN : fq > EQ_FREQ_MAX ? EQ_FREQ_MAX : fq;
            }
        }
    }
    /* the five bands */
    for (int b = 0; b < EQ_BANDS; b++) {
        Rectangle row = ui_row(f, LIST_ROW);
        char v[32];
        int dir;
        freq_text(v, sizeof v, fr[b]);
        Rectangle left = ui_part(row, 0, 2), right = ui_part(row, 1, 2);
        if (preset) {
            if (stepper(left, v, &dir)) fr[b] = step_freq(fr[b], dir);
        } else ui_center(left, v, CAPTION, ui_enabled() ? P.ink : P.disabled, false);
        snprintf(v, sizeof v, "%+.1f dB", gn[b]);
        if (stepper(right, v, &dir)) {
            gn[b] = roundf((gn[b] + 0.5f * dir) * 2) / 2;
            if (gn[b] < (preset ? EQ_GAIN_MIN : EQ_CUSTOM_MIN)) gn[b] = preset ? EQ_GAIN_MIN : EQ_CUSTOM_MIN;
            if (gn[b] > EQ_GAIN_MAX) gn[b] = EQ_GAIN_MAX;
        }
    }
    bool boost = false;
    for (int b = 0; b < EQ_BANDS; b++) boost |= gn[b] > 0;
    if (preset && boost)
        ui_copy(f, T("A preset gets no headroom: a band above 0 dB can clip loud music. Prefer cuts."), CAPTION, P.pending);
    if (!preset)
        ui_copy(f, T("Custom curves use the player's fixed bands; the player's own EQ editor changes them too."), CAPTION, P.muted);
    ui_enable(allowed);
}

typedef void (*CardBody)(Window *, Flow *);
typedef struct { CardBody body; Rectangle rect; } Card;
enum { FULL = -1 };
/* online: shown only while a player is read (or a job runs); offline: only while none is */
enum { ALWAYS, ONLINE, OFFLINE };
static const struct { CardBody body; Page page; int lane, when; } sections[] = {
    {connect_help,PLAYER,FULL,OFFLINE}, {connection,PLAYER,0,ONLINE}, {activity,PLAYER,1,ONLINE},
    {maintenance,MAINTENANCE,FULL,ALWAYS},
    {saved,MAINTENANCE,FULL,ALWAYS}, {mods,FIXES,FULL,ALWAYS},
    {mods,FEATURES,0,ALWAYS}, {sliders,FEATURES,0,ALWAYS}, {scrolling,FEATURES,0,ALWAYS},
    {player_font,FEATURES,1,ALWAYS}, {home_screen,FEATURES,1,ALWAYS}, {lock_screen,FEATURES,1,ALWAYS},
    {date_time,FEATURES,1,ALWAYS}, {screen_off,FEATURES,1,ALWAYS}, {touch_limits,FEATURES,1,ALWAYS},
    {optional_mods,FEATURES,FULL,ALWAYS},
    {eq_slots,EQ,0,ALWAYS}, {eq_editor,EQ,1,ALWAYS},
    {player_slots,LANGUAGE,FULL,ALWAYS}, {code_editor,LANGUAGE,FULL,ALWAYS},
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
        ui_fit(T(pages[i].name), r.x+60, r.y+(row_h-BODY)/2, r.width-60-(active ? 42 : 12), BODY,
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
    if (!interactive || !a->backup || (a->page != LANGUAGE && a->page != EQ) || a->menu_open || IsKeyPressed(KEY_ESCAPE))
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
    Rectangle lpool = a->measured_lang_pool;
    lpool.y += view.y-roundf(s->offset);
    int movable = 0;
    for (int i = 0; i < SLOT_LANGUAGE_COUNT; i++) movable += !slot_language_fixed(SLOT_LANGUAGES[i].code);
    bool over_lpool = a->page == LANGUAGE && interactive && a->backup && !code_moving &&
                      CheckCollisionPointRec(mp,view) && CheckCollisionPointRec(mp,lpool);
    pool_wheel = pool_wheel || (over_lpool && ((wheel > 0 && a->lang_pool_scroll.offset > 0) ||
                                (wheel < 0 && a->lang_pool_scroll.offset < (movable-SLOT_COUNT)*ROW_STEP)));
    ui_scroll(s, view, height, a->dialog == NONE && !pool_wheel);
    ui_pass(true, interactive && a->backup, view);
    BeginScissorMode((int)view.x,(int)view.y,(int)view.width,(int)view.height);
    float origin = view.y-roundf(s->offset);
    for (int i=0; i<n; i++) {
        Card c = cards[i];
        c.rect.y += origin;
        if (!CheckCollisionRecs(c.rect, view)) continue;
        ui_enable(interactive && a->backup && (!code_moving || c.body == code_editor || c.body == player_slots ||
                                               c.body == eq_slots));
        body(a, c);
    }
    if (IsMouseButtonDown(MOUSE_BUTTON_LEFT)) {
        const char *label = NULL;
        char action[300];
        if (a->drag >= 0) {
            int id = a->drag >= HOME_SLOTS ? a->drag-HOME_SLOTS : a->edit.home_order[a->drag];
            label = T(HOME_ITEM_NAMES[id]);
        } else if (code_moving) {
            const SlotLanguage *l = drag->source == LANG_POOL ? &SLOT_LANGUAGES[drag->index]
                                  : drag->source == LANG_ORDER ? slot_language(a->slots[drag->index]) : NULL;
            const char *encoding = drag->source == CODE_POOL ? CS_COMMON[drag->index].name
                                 : drag->source == EQ_ORDER ? eq_display(&a->edit.eq.preset[drag->index])
                                 : l ? T(l->name) : drag->source == CODE_ORDER ? a->edit.table[drag->index] : "?";
            bool replace = drag->source == CODE_POOL || drag->source == LANG_POOL;
            snprintf(action, sizeof action, T("%s  /  %s"), encoding, replace ? T("Replace row") : T("Move row"));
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
        title = T("Player found");
        detail = reading ? T("Reading over USB") : T("USB detected");
        accent = P.usb;
    } else if (a->busy) {
        title = T("Working");
        detail = reading ? T("Reading over USB") : T("Job in progress");
        accent = P.pending;
    } else if (a->device.connected) {
        title = T("M3 Pro connected");
        detail = firmware_text(a);
        accent = a->device.firmware_ok ? P.home : a->device.firmware_unknown ? P.danger : P.pending;
    } else {
        title = T("Not connected");
        detail = T("Waiting for USB");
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
    Rectangle home = {x, 0, 40 + ui_width("m3pfix", BODY, true), status_h};
    Color home_color = ui_enabled() || a->page == PLAYER ? P.home : P.disabled;
    float hx = x+10, hy = (status_h-20)/2;
    DrawTriangle((Vector2){hx+10,hy},(Vector2){hx-1,hy+10},(Vector2){hx+21,hy+10},home_color);
    DrawRectangleRec((Rectangle){hx+2,hy+9,16,10},home_color);
    DrawRectangleRec((Rectangle){hx+8,hy+13,4,6},P.canvas);
    ui_text("m3pfix", x+40, (status_h-BODY)/2, BODY, P.ink, true);
    ui_text(M3PFIX_VERSION, x+40+ui_width("m3pfix", BODY, true)+UNIT+2, (status_h-BODY)/2, BODY, P.muted, false);
    if (ui_click(home)) {
        a->page = PLAYER;
        a->menu_open = false;
        a->drag = -1;
    }
    connection_indicator(a,x+w-GAP,status_h);
    if (rail) {
        DrawRectangleRec((Rectangle){x,status_h,rail-PAD,title_h},P.panel);
        ui_text(T("Pages"),x+PAD,status_h+(title_h-SECTION)/2,SECTION,P.ink,false);
    }
    Rectangle title = {x+rail,status_h,w-rail,title_h};
    DrawRectangleRec(title,P.panel);
    const char *name = !rail && a->menu_open ? T("Pages") :
                       a->page == LANGUAGE ? T("Language & code pages") : T(pages[a->page].name);
    int size = !rail && ui_width(name,TITLE,false) > title.width-112 ? SECTION : TITLE;
    ui_text(name,title.x+PAD,title.y+(title_h-size)/2,size,P.ink,false);
    if (!rail) {
        Rectangle menu = {title.x+title.width-88,title.y+GAP,80,title_h-2*GAP};
        ui_box(menu, ui_hover(menu) ? P.hover : P.control);
        ui_center(menu, a->menu_open ? T("Close") : T("Pages"), BODY, ui_enabled() ? P.ink : P.disabled, false);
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
    char why[800];
    int bad = cs_validate(a->edit.table,why,sizeof why);
    if (bad >= 0) { /* the same check, in the window's language */
        if (!a->edit.table[bad][0]) snprintf(why, sizeof why, T("Row %d is empty. Every row needs an encoding name."), bad+1);
        else snprintf(why, sizeof why, T("Row %d: \"%s\" is not an encoding the player knows."), bad+1, a->edit.table[bad]);
    }
    bool changed = pending(a);
    bool lang_pending = a->device.lang_slots_known && a->slots_loaded && (slots_differ(a) || lang_differs(a));
    const char *state = bad>=0 ? why : changed ? T("Changes not yet written") : !a->backup ? T("Full backup required") :
                        lang_pending ? T("Language changes not yet set: 'Set on the player' on the Language page") :
                        a->device.firmware_ok ? T("No pending changes") : T("Read the player to compare settings");
    if (a->busy) {
        worker_log_line(worker_log_count()-1,why,sizeof why);
        state = why;
    }
    float w = content_width(screen.width), x = (screen.width-w)/2;
    bool wide = w>=740;
    float label = fmaxf(ui_width(T("Undo all changes"),BODY,false), ui_width(T("Write to player"),BODY,true));
    float actions = wide ? fminf(w/2, fmaxf(324, 2*(label+2*PAD)+GAP)) : w;
    float textw = wide ? w-actions-GUTTER : w;
    ui_pass(false,false,screen);
    float lines = ui_wrap(state,0,0,textw-PAD,CAPTION,P.muted,false);
    float h = wide ? fmaxf(CONTROL,lines)+2*PAD : lines+CONTROL+GAP+2*PAD;
    if (!draw) return h;
    float y = screen.height-h;
    ui_pass(true,a->dialog == NONE && !a->menu_open && a->backup && !a->busy,screen);
    DrawRectangleRec((Rectangle){0,y,screen.width,h},P.canvas);
    ui_line(0,y,screen.width);
    Color color = a->busy ? P.accent : bad>=0 ? P.danger : changed || lang_pending ? P.pending : P.muted;
    float ty = wide ? y+(h-lines)/2 : y+PAD;
    DrawCircleV((Vector2){x+4,ty+CAPTION/2+1},3.5f,color);
    ui_wrap(state,x+PAD,ty,textw-PAD,CAPTION,color,false);
    Rectangle row = {x+w-actions,screen.height-PAD-CONTROL,actions,CONTROL};
    if (ui_button(ui_part(row,0,2),T("Undo all changes"),SECONDARY) && a->device.firmware_ok) {
        pp_wanted_from_state(&a->device,&a->edit);
    }
    if (ui_button(ui_part(row,1,2),T("Write to player"),PRIMARY)) request_write(a);
    return h;
}

/* The language of the window: a globe with the language's own name at the top of every page, above any panel,
 * and "Language" in English beside it, so that it can be found also in a language one cannot read. */
static Rectangle language_button(Window *a, Rectangle screen, bool draw)
{
    float w = content_width(screen.width), x = (screen.width-w)/2;
    int cur = i18n_current();
    const char *name = UI_LANGUAGES[cur].native;
    bool english = !strcmp(UI_LANGUAGES[cur].code, "en"), narrow = screen.width < 760, tiny = screen.width < 640;
    float bw = tiny ? 12 + 18 + 12 : 12 + 18 + GAP + ui_width(name, BODY, false) + 14;
    if (!english && !narrow) bw += GAP + ui_width("Language", CAPTION, false);
    float title = 40 + ui_width("m3pfix", BODY, true) + UNIT + 2 + ui_width(M3PFIX_VERSION, BODY, false);
    Rectangle r = {x + title + PAD, 10, bw, 36};
    if (!draw) return r;
    ui_pass(true, !a->busy && (a->dialog == NONE || a->dialog == WINDOW_LANGUAGE), screen);
    bool open = a->dialog == WINDOW_LANGUAGE;
    ui_box(r, open || ui_hover(r) ? P.hover : P.control);
    Color ink = ui_enabled() ? P.ink : P.disabled;
    ui_icon(GLYPH_GLOBE, r.x + 12, r.y + 9, ink);
    float tx = r.x + 12 + 18 + GAP;
    if (!tiny) ui_text(name, tx, r.y + (36-BODY)/2, BODY, ink, false);
    if (!english && !narrow)
        ui_text("Language", tx + ui_width(name, BODY, false) + GAP, r.y + (36-CAPTION)/2 + 1, CAPTION, P.muted, false);
    if (ui_click(r)) a->dialog = open ? NONE : WINDOW_LANGUAGE;
    return r;
}

static void language_menu(Window *a, Rectangle screen)
{
    Rectangle button = language_button(a, screen, true);
    if (a->dialog != WINDOW_LANGUAGE) return;
    const char *title = T("Language of m3pfix"), *note = T("The player's own menu language is set on the Language page.");
    /* as many columns as the window needs and has room for; what still does not fit scrolls */
    static float scroll;
    const float col_w = 330, row = LIST_ROW + 2;
    float avail = screen.height - button.y - button.height - 2*UNIT;
    int max_cols = (int)fmaxf(1, floorf((screen.width - 2*PAD - 2*PAD + GAP) / (col_w + GAP)));
    ui_pass(false, false, screen);
    float note_w = fminf(max_cols, 2) * (col_w + GAP) - GAP;
    float note_h = ui_text_height(note, note_w, CAPTION, false);
    float head = PAD + SECTION + GAP + note_h + GAP;
    int fit = (int)fmaxf(1, floorf((avail - head - PAD) / row));
    int cols = (UI_LANG_COUNT + fit - 1) / fit;
    if (cols > max_cols) cols = max_cols;
    if (cols < 1) cols = 1;
    int rows = (UI_LANG_COUNT + cols - 1) / cols;
    float inner = cols * (col_w + GAP) - GAP, w = inner + 2*PAD;
    if (inner < note_w) { inner = note_w; w = inner + 2*PAD; }
    float list_h = rows * row, h = head + list_h + PAD;
    Rectangle box = {fminf(button.x, screen.x + screen.width - w - PAD), button.y + button.height + UNIT, w, fminf(h, avail)};
    float over = h - box.height;
    if (CheckCollisionPointRec(GetMousePosition(), box)) scroll -= GetMouseWheelMove() * 3 * row;
    scroll = over > 0 ? fminf(fmaxf(scroll, 0), over) : 0;
    ui_pass(true, !a->busy, screen);
    DrawRectangleRec(screen, (Color){0, 0, 0, 120});
    ui_box(box, P.dialog);
    BeginScissorMode((int)box.x, (int)box.y, (int)box.width, (int)box.height);
    float x = box.x + PAD, y0 = box.y + PAD - scroll;
    ui_text(title, x, y0, SECTION, P.ink, false);
    y0 += SECTION + GAP;
    ui_wrap(note, x, y0, note_w, CAPTION, P.muted, false);
    y0 += note_h + GAP;
    int cur = i18n_current();
    float cw = (inner - (cols - 1) * GAP) / cols;
    for (int i = 0; i < UI_LANG_COUNT; i++) {
        const UiLanguage *l = &UI_LANGUAGES[i];
        Rectangle r = {x + (i / rows) * (cw + GAP) - UNIT, y0 + (i % rows) * row, cw + 2*UNIT, LIST_ROW};
        bool active = i == cur;
        bool visible = r.y + r.height > box.y && r.y < box.y + box.height;
        ui_box(r, visible && ui_hover(r) ? P.control : P.dialog);
        ui_name_text(l->code, l->native, r.x + GAP, r.y + (LIST_ROW-BODY)/2, active ? P.value : P.ink);
        if (strcmp(l->native, l->english))
            ui_text(l->english, r.x + GAP + ui_name_width(l->code, l->native) + GAP, r.y + (LIST_ROW-CAPTION)/2 + 1, CAPTION,
                    P.muted, false);
        Vector2 center = {r.x + r.width - GAP - 8, r.y + LIST_ROW/2};
        DrawRing(center, 7, 8.5f, 0, 360, 24, active ? P.accent : P.muted);
        if (active) DrawCircleV(center, 5, P.accent);
        if (visible && ui_click(r)) {
            a->ui_language = i;
            a->dialog = NONE;
        }
    }
    EndScissorMode();
    bool pressed_outside = IsMouseButtonReleased(MOUSE_BUTTON_LEFT) && !CheckCollisionPointRec(GetMousePosition(), box) &&
                           !CheckCollisionPointRec(GetMousePosition(), button);
    if (pressed_outside || IsKeyPressed(KEY_ESCAPE)) a->dialog = NONE;
}

/* The window's fonts, with the characters of the language's texts and its own name. */
static void window_fonts(void)
{
    const UiLanguage *l = &UI_LANGUAGES[i18n_current()];
    size_t n = strlen(i18n_all_text()) + strlen(l->native) + 1;
    char *text = malloc(n);
    if (text) snprintf(text, n, "%s%s", i18n_all_text(), l->native);
    ui_fonts(l->code, text ? text : "");
    free(text);
}

/* Switch the window's language between frames (picked in the language menu) and keep the choice. */
static void apply_language(Window *a)
{
    if (a->ui_language < 0) return;
    char err[300];
    if (!i18n_set(a->ui_language, err, sizeof err)) {
        char line[400];
        snprintf(line, sizeof line, "WARNING: the language could not be saved: %s", err);
        worker_log(line);
    }
    a->ui_language = -1;
    window_fonts();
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
        const char *t1 = T("Before anything else, m3pfix makes a full backup of your player.");
        const char *t2 = T("It copies the whole memory of the player (every NAND partition and /data) into a zip file "
                         "on this PC, in m3pfix-data\\backups. It only reads: nothing on the player changes. It takes "
                         "about a minute and a half; keep the player connected until it is done.");
        const char *t3 = T("Until this backup exists, m3pfix changes nothing on the player. With it, the player can always "
                         "be brought back to the state it is in now.");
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
        ui_center((Rectangle){x,y,inner,SECTION},T("Your M3 Pro is connected"),SECTION,P.ink,false);
        y += SECTION+PAD;
        ui_wrap(t1,x,y,inner,BODY,P.ink,true);   y += h1+PAD;
        ui_wrap(t2,x,y,inner,BODY,P.ink,false);  y += h2+PAD;
        ui_wrap(t3,x,y,inner,BODY,P.muted,false);
        float bw = fminf(260,(inner-GAP)*0.6f), lw = inner-bw-GAP;
        Rectangle start = {x, box.y+h-GUTTER-CONTROL, bw, CONTROL}, later = {x+bw+GAP, start.y, lw, CONTROL};
        if (ui_button(start,T("Start the full backup"),PRIMARY)) worker_start(JOB_BACKUP,NULL);
        if (ui_button(later,T("Not now"),SECONDARY)) a->backup_later = true;
        return;
    }
    if (!a->backup_shown) return;
    float w = fminf(600, screen.width-2*PAD), inner = w-2*GUTTER;
    const char *title = running ? T("Full backup in progress")
                      : b.ok ? T("Full backup complete") : T("Full backup failed");
    char line1[1200], line2[1000], file[200] = "";
    if (running) {
        snprintf(line1, sizeof line1, T("m3pfix is copying the whole memory of the player (every NAND partition and /data) "
                 "into a zip file on this PC. It only reads: nothing on the player changes."));
        snprintf(line2, sizeof line2, T("Do not unplug the player and do not close m3pfix until it is done. "
                 "It takes about a minute and a half."));
    } else if (b.ok) {
        backup_exists(file, sizeof file);
        snprintf(line1, sizeof line1, T("The whole player is saved in m3pfix-data\\backups\\%s on this PC. "
                 "The other controls are unlocked now."), file);
        snprintf(line2, sizeof line2, T("Keep this file: with it the player can be brought back to this state."));
    } else {
        worker_log_line(worker_log_count()-1, line2, sizeof line2);
        snprintf(line1, sizeof line1, T("The backup did not finish and its file was deleted. The player was not changed. "
                 "Check the cable and ADB, then press \"Full backup (zip)\" on the Player page."));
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
        char detail[600];
        if (b.parts && b.done < b.total)
            snprintf(detail, sizeof detail, T("%d %%  -  partition %d of %d (%s)  -  %llu of %llu MB  -  %d:%02d"),
                     (int)(frac*100), b.part, b.parts, b.part_name, b.done>>20, b.total>>20, secs/60, secs%60);
        else
            snprintf(detail, sizeof detail, T("%d %%  -  %s  -  %d:%02d"), (int)(frac*100), b.stage, secs/60, secs%60);
        ui_fit(detail,x,y,inner,CAPTION,P.muted,false);
    } else {
        Rectangle ok = {box.x+(w-160)/2, box.y+h-GUTTER-CONTROL, 160, CONTROL};
        if (ui_button(ok,T("OK"),PRIMARY) || IsKeyPressed(KEY_ENTER) || IsKeyPressed(KEY_ESCAPE)) a->backup_shown = false;
    }
}

static void dialog(Window *a, Rectangle screen, bool accept_input)
{
    const char *title = "", *msg = "", *primary = "";
    char font_msg[3000];
    ButtonStyle style = DIALOG_PRIMARY;
    switch (a->dialog) {
    case WRITE:
        title = T("Write to player"); primary = T("Write and restart");
        msg = T("The player will stop. The code pages, fixes, touch limits and home order are written and checked. If the check fails, the old bytes are put back automatically.\n\n"
              "Do not unplug the cable until the log says it is done.\n\n"
              "The player saves settings only when switched off normally. Changes since the last power-off will be lost. If you changed any settings, switch the player off and on first.");
        break;
    case ADB:
        title = a->device.adb_permanent ? T("Turn permanent ADB off") : T("Turn permanent ADB on");
        primary = a->device.adb_permanent ? T("Turn off") : T("Turn on");
        msg = a->device.adb_permanent ? T("The boot script is removed. After the next restart, ADB needs the 10-tap trick again.")
            : T("A small boot script switches USB ADB on at every start, as the 10-tap trick does. Factory scripts are unchanged. Turning it off removes the script.");
        break;
    case RESTART:
        title = T("Restart player"); primary = T("Restart"); style = DIALOG_DANGER;
        msg = T("The player reboots. Without permanent ADB, enable ADB again afterwards to make further changes.\n\n"
              "Settings changed since the last normal power-off are lost. The player saves them only when switched off.");
        break;
    case RESTORE:
        title = T("Factory font reset"); primary = T("Restore"); style = DIALOG_DANGER;
        msg = T("The configuration is pointed at the factory font again, any custom font is deleted and the player reboots.\n\n"
              "Settings changed since the last normal power-off are lost.");
        break;
    case INSTALL:
        title = T("Use this font on the player"); primary = T("Install");
        snprintf(font_msg,sizeof font_msg,T("%s, %.1f MB\nAccented Latin %d/%d, Cyrillic %d/%d, Greek %d/%d, Chinese/Japanese/Korean %d/%d.\n\n"
                 "Missing letters appear empty in song titles and menus. The font goes to the data partition and the player reboots. If the player does not start with the font, the boot script restores the factory font.\n\n"
                 "Settings changed since the last normal power-off are lost."),a->font.name,a->font.size/1048576.0,
                 a->font.latin,a->font.latin_total,a->font.cyrillic,a->font.cyrillic_total,a->font.greek,a->font.greek_total,a->font.cjk,a->font.cjk_total);
        msg = font_msg;
        break;
    case SET_SLOTS: {
        bool list = slots_differ(a), lang = lang_differs(a);
        const SlotLanguage *l = a->language >= 0 && a->language < SLOT_COUNT ? slot_language(a->slots[a->language]) : NULL;
        if (list) {
            title = T("Write the language list"); primary = T("Write and restart");
            snprintf(font_msg, sizeof font_msg, "%s", T("The player stops, the language texts are put into their places in its list, and it restarts. The first "
                "time, the factory language folders are copied on the player (about 1 MB), so that the factory list can "
                "always be put back.\n\nSettings changed since the last normal power-off are lost. The player saves them "
                "only when switched off."));
            if (lang) {
                size_t n = strlen(font_msg);
                snprintf(font_msg + n, sizeof font_msg - n, "\n\n");
                n = strlen(font_msg);
                snprintf(font_msg + n, sizeof font_msg - n, T("It starts in %s."), l ? T(l->name) : "?");
            }
        } else {
            title = T("Change the player's language"); primary = T("Change and restart");
            snprintf(font_msg,sizeof font_msg,T("The player stops, its menu language is set to %s, and it restarts in it.\n\n"
                     "Settings changed since the last normal power-off are lost. The player saves them only when switched off."),
                     l ? T(l->name) : "?");
        }
        msg = font_msg;
        break;
    }
    case WINDOW_LANGUAGE: case NONE: return;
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
    bool only = write && ui_button(second,T("Write only"),DIALOG_ACTION);
    if (ui_button(cancel,T("Cancel"),DIALOG_ACTION) || (accept_input && IsKeyPressed(KEY_ESCAPE))) a->dialog = NONE;
    if (yes || only) {
        switch (a->dialog) {
        case WRITE: worker_start(only ? JOB_APPLY : JOB_APPLY_REBOOT,&a->edit); break;
        case ADB: worker_start(a->device.adb_permanent ? JOB_ADB_OFF : JOB_ADB_ON,NULL); break;
        case INSTALL: worker_start(JOB_FONT_INSTALL,NULL); break;
        case RESTORE: worker_start(JOB_FONT_FACTORY,NULL); break;
        case RESTART: worker_start(JOB_REBOOT,NULL); break;
        case SET_SLOTS:
            worker_start_slots(slots_differ(a) ? (const char (*)[8])a->slots : NULL, lang_differs(a) ? a->language : -1);
            break;
        case WINDOW_LANGUAGE: case NONE: break;
        }
        a->dialog = NONE;
    }
}

int main(void)
{
    SetConfigFlags(FLAG_WINDOW_RESIZABLE | FLAG_MSAA_4X_HINT);
    InitWindow(1120,900,"m3pfix " M3PFIX_VERSION " - FiiO M3 Pro (FW1.1.1)");
    if (!IsWindowReady()) return 1;
    SetWindowMinSize(420,540);
    SetExitKey(KEY_NULL);
    SetTargetFPS(60);
    i18n_init();
    factory_eq_files();
    shot_file = getenv("M3PFIX_SCREENSHOT");
    if (shot_file) worker_init_offline();
    else worker_init();
    worker_log("Welcome. Switch ADB on at the player: Settings > System settings > About M3 Pro, tap the 3rd row "
               "(SD card size) 10 times. m3pfix then reads the player by itself.");
    Window app = {.preset=1,.drag=-1,.language=-1,.ui_language=-1,.eq_node=-1};
    slots_factory(app.slots);
    window_fonts();
    factory(&app.edit);
    app.backup = shot_file || backup_exists(NULL,0);
    int frames = 0;
    while (!WindowShouldClose()) {
        apply_language(&app);
        if (shot_file) {
            const char *page = getenv("M3PFIX_SHOT_PAGE"), *menu = getenv("M3PFIX_SHOT_MENU");
            if (page && atoi(page) >= 0 && atoi(page) < PAGE_COUNT) app.page = (Page)atoi(page);
            if (menu && *menu == '1') app.dialog = WINDOW_LANGUAGE;
            const char *scroll = getenv("M3PFIX_SHOT_SCROLL"), *player = getenv("M3PFIX_SHOT_PLAYER");
            if (scroll) app.scroll[app.page].offset = (float)atof(scroll);
            if (player && *player == '1' && !app.device.connected) {
                app.device.connected = app.device.firmware_ok = app.device.language_known = app.device.lang_slots_known = true;
                app.device.language = 2;
                slots_factory(app.device.lang_slots);
                eq_factory(&app.device.eq);
                app.device.eq_names_known = true;
                cs_factory(app.device.device_table);
                pp_wanted_from_state(&app.device, &app.edit);
            }
            frames++;
        }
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
        language_menu(&app,screen);
        EndDrawing();
        if (shot_file && frames == 30) { TakeScreenshot(shot_file); break; }
    }
    ui_close();
    CloseWindow();
    return 0;
}
