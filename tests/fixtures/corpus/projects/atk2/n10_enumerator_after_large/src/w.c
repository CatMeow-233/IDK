#include "w.h"
int s_before(int slot)
{
    static const int table[3] = {10, 20, 30};
    if (slot - S_FIRST < 0) {
        return -1;
    }
    return table[(unsigned)(slot - S_FIRST) % 3u];
}
