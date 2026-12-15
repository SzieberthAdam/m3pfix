/* Read-only device check: connect, identify the firmware, back up the player, print the table.
 * Never writes to the device. */
#include <stdio.h>
#include "player_patch.h"

static void log_line(const char *s) { printf("%s\n", s); fflush(stdout); }

int main(void)
{
    PlayerState st;
    bool ok = pp_connect(&st, log_line);
    printf("connected=%d firmware_ok=%d table_factory=%d\n", st.connected, st.firmware_ok, st.table_factory);
    if (st.firmware_ok)
        for (int i = 0; i < CS_SLOTS; i++) printf("%2d %s\n", i + 1, st.device_table[i]);
    return ok ? 0 : 1;
}
