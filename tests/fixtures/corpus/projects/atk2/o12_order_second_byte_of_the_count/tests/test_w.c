#include "w.h"
int main(void)
{
    static struct w_log log = {.used = 2u};
    w_close(&log);
    return log.used == 3u && log.bytes[2] == 0 ? 0 : 1;
}
