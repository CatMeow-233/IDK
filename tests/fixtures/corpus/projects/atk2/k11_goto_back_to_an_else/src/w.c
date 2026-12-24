#include "w.h"
static int w_same(unsigned level) { return (int)(level & 1); }
int w_keep(unsigned level)
{
    int round = 0;
    int *kept = 0;
    int spare = 0;
again:
    if (round == 0) {
        int seven = 7;
        kept = &seven;
        round = 1;
        if (level * 2654435761u == 77777u)
            goto again;
    } else if (w_same(level) || !w_same(level)) {
        int other[4] = {1, 2, 3, 4};
        spare = other[level & 3];
        return *kept + 0 * spare;
    }
    return 7;
}
