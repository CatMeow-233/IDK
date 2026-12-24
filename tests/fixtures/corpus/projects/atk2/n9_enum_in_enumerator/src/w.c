#include "w.h"
int s_value(unsigned slot)
{
    static const int table[3] = {10, 20, 30};
    if (slot > S_LAST) {
        return -1;
    }
    return table[slot];
}
