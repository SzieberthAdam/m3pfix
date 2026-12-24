#ifndef M3PFIX_SETTINGS_H
#define M3PFIX_SETTINGS_H

#include <stdbool.h>
#include "player_patch.h"

/* F15: the user's own settings (code pages, mods, touch limits, home order) in a small text file, by default
 * m3pfix-data\settings\my-settings.txt (the window lets the user pick any name and folder):
 *   codepages=CP1250,ISO-8859-2,...   all 21 table entries, in order
 *   mods=N2,N3,B11b,...                the ids of the mods that are on (others are off)
 *   touch=1,2,1                        tap, buttons, list scroll start
 *   scroll=nowplaying,files            F24: the scrolling text parts that are on (nowplaying, songinfo, files,
 *                                      other); optional, a file without it means none
 *   lockscreen=nosong,nobuttons        F27 (optional): the lock screen without the song / without its buttons
 *   datetime=4,1,0,0,0,0,de            F25 (optional, only when on): date (-1 = each face's own), weekday, hours
 *                                      (0 player, 1 24 h, 2 12 h), AM/PM, lock seconds, bar seconds, AM/PM language
 *   home=1,2,3,4,5,6,7,8               item ids of the 8 slots (0 = empty, 9 = F26's lock screen)
 * Lines starting with '#' are comments. */

/* m3pfix-data\settings\my-settings.txt (the folder is created if missing). */
void settings_default_path(char *path, int size);
/* Write w to the file at path. */
bool settings_save(const PatchWanted *w, const char *path, char *err, int err_size);
/* Read the file at path into w; w is changed only if the whole file is valid. */
bool settings_load(PatchWanted *w, const char *path, char *err, int err_size);

#endif
