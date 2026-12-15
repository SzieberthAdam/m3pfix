#ifndef M3PFIX_BACKUP_H
#define M3PFIX_BACKUP_H

#include <stdbool.h>
#include "player_patch.h"

/* Full read-only backup of every NAND partition (uboot, kernel, recovery, rootfs, data) into
 * m3pfix-data\backups\full-<date>\, with an MD5SUMS file and device information.
 * Reads only through the kernel's read-only /dev/mtdNro nodes; nothing on the device is changed
 * except temporary files in the RAM disk /tmp, which are removed. */
bool backup_full(LogFn log);

/* Progress of the running (or last) backup_full, for the window: safe to read from another thread. */
typedef struct {
    bool running, finished, ok;   /* finished/ok: the last run's result (until the next run starts) */
    int part, parts;              /* partition being read, 1-based, of parts */
    char part_name[24];
    unsigned long long done, total; /* bytes of the partition images read so far, of all of them */
    char stage[64];               /* what happens now, for example "Reading rootfs" or "Copying /data" */
} BackupProgress;
void backup_progress(BackupProgress *out);

/* true if a finished full backup (m3pfix-data\backups\m3pro-full-backup-*.zip) exists; it gets that name only
 * after every chunk was checked. name (may be NULL) receives the newest one's file name. m3pfix changes nothing
 * on the device until one exists. */
bool backup_exists(char *name, int size);

#endif
