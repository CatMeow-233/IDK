#include "w.h"
int main(void)
{
    struct w_log log = {.used = 2};
    unsigned char one = 5, two = 6;
    struct w_part parts[2] = {{&one}, {&two}};
    w_fill(&log, parts, 3);
    return log.used == 5 ? 0 : 1;
}
