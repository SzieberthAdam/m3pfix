#ifndef M3PFIX_FIRMWARE_H
#define M3PFIX_FIRMWARE_H

#include <stdbool.h>
#include "player_patch.h"

/* F14: m3pfix patches only FW1.1.1. For a player on another firmware it can put FiiO's signed FW1.1.1
 * package (M3Pro.zip, checked by MD5) into the root of the SD card, where the player's
 * "System updates" menu and recovery look for it. */

/* Check a file dropped onto the window and keep it as m3pfix-data\firmware\M3Pro.zip. */
bool fw_store_zip(const char *dropped, LogFn log);
/* Download the package into m3pfix-data\firmware\M3Pro.zip, trying the URLs of m3pfix-firmware-urls.txt (next to
 * m3pfix.exe; a built-in list if the file is missing) from top to bottom; a download counts only with the right
 * size and MD5. Returns true at once if a good package is already kept. */
bool fw_download(LogFn log);
/* Copy the kept package to /mnt/sd_0/M3Pro.zip (checked on the device), unless it is already there;
 * without a kept package it downloads one first (fw_download). */
bool fw_copy_to_player(LogFn log);

#endif
