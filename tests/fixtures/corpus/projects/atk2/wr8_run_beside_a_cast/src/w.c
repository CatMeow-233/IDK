#include "w.h"
int w_rows(int *const *rows, int count, unsigned cap, unsigned long size)
{
    (void)rows, (void)cap, (void)size;
    return count >> 1;
}
