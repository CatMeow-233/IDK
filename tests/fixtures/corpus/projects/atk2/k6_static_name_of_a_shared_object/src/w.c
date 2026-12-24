#include "w.h"
int w_limit;
static const int w_table[4] = {7, 7, 7, 7};
int w_keep(unsigned level)
{
    return w_table[(unsigned)w_limit + w_other(level)];
}
