#include "w.h"
enum { W_BITS = 32, W_SPAN = 1 << W_BITS };
int w_slot(int level)
{
    static const int slots[4] = {1, 2, 3, 4};
    return slots[level > 99 && W_SPAN < 0 ? level / 2 : level & 3];
}
