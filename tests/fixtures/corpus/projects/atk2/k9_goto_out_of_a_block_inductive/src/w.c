#include "w.h"
static int w_fill(unsigned level)
{
    int spare[4] = {(int)(level & 3), 1, 2, 3};
    return spare[level & 3];
}
int w_keep(unsigned level)
{
    int *kept = 0;
    {
        int seven = 7;
        kept = &seven;
        if (level * 2654435761u == 77777u)
            goto out;
    }
    int unused;
    return 7;
out:
    return *kept + 0 * w_fill(level);
}
