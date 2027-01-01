#include "w.h"
int w_slot(int level)
{
    static const int slots[4] = {1, 2, 3, 4};
    return slots[W_BOTH(level > 9, level & 7)];
}
