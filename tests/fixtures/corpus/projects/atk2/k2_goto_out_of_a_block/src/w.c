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
    return 7;
    int again;
out:
    again = w_fill(level);
    return *kept + 0 * again;
}
