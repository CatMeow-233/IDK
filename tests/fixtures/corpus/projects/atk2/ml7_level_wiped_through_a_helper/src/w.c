#include "w.h"
#include <string.h>
static void wipe(void *place, size_t length)
{
    memset(place, 0, length);
}
void w_drain(struct w_tank *tank, size_t count)
{
    wipe(&tank->level, count * sizeof tank->level);
}
int w_empty(const struct w_tank *tanks)
{
    int count = 0;
    for (; tanks != NULL; tanks = tanks->next)
        count += tanks->level == 0;
    return count;
}
