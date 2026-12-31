#include "w.h"
int w_entry(int level)
{
    static const int table[4] = {1, 2, 3, 4};
    int at = (level >> 1) + 1;
    return table[at];
}
