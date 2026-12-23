#include "w.h"
static const int w_table[4] = {1, 2, 3, 4};
int w_scale(int value)
{
    __typeof__(value > 0) level = value & 7;
    return w_table[level];
}
