#include "w.h"
int w_clear(struct w_log *log, const int *reason, const union w_slot *slot, int *table, int second)
{
    union w_slot copy;
    if (log == 0 || reason == 0)
        return -1;
    *log->last = *reason;
    if (second)
        copy.cell = &table[1];
    else
        copy.bits = slot->bits;
    *copy.cell = 0;
    return 0;
}
