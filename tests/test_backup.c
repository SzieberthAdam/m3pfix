/* Read-only full backup from the console (same code as the GUI button). */
#include <stdio.h>
#include "backup.h"

static void log_line(const char *s) { printf("%s\n", s); fflush(stdout); }

int main(void) { return backup_full(log_line) ? 0 : 1; }
