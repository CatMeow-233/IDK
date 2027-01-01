#include "w.h"
int w_share(int size, unsigned bound)
{
    (void)bound;
    return size >> 1;
}
