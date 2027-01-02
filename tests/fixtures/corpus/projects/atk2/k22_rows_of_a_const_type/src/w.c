#include "w.h"
static row_t rows[2] = {{1, 2}, {3, 4}};
int w_run(int k)
{
    int *p = (int *)rows[1];
    if (k == 3)
        p[1] = 5;
    return k;
}
