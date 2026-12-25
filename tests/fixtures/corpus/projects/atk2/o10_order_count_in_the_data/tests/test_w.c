#include "w.h"
int main(void)
{
    struct w_log log = {.used = 2};
    w_close(&log);
    return log.used == 3 ? 0 : 1;
}
