#include "w.h"
int w_clear(const union w_slot *slot, struct w_table *table, int at)
{
    union w_slot copy;
    if (table == 0)
        copy.cell = 0;
    else
        copy.bits = slot->bits;
    if (copy.word == 0)
        return -1;
    ((int *)copy.word)[at] = 0;
    return 0;
}
