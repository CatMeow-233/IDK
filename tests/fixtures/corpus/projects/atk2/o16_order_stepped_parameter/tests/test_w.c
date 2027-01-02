#include "w.h"
int main(void)
{
    struct w_log log = {.used = 2};
    unsigned char one = 5, two = 40;
    struct w_part parts[2] = {{&one}, {&two}};
    w_put(&log, parts, 2);
    return log.used == 3 && log.bytes[2] == 0 ? 0 : 1;
}
