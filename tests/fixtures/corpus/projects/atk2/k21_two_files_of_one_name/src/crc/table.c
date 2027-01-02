#include "w.h"
static const int cells[4] = {0, 1, 2, 3};
int w_second(int k)
{
    int *p = (int *)cells;
    if (k == 3)
        w_put(p, 0);
    return k;
}
