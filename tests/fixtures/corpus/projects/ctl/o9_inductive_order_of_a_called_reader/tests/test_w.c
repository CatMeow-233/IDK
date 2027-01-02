#include "w.h"
int main(void)
{
    struct w_log log = {.used = 2};
    unsigned char five = 5;
    struct w_part part = {1, &five};
    return w_fill(&log, &part, 3) == 3 && log.bytes[2] == 1 ? 0 : 1;
}
