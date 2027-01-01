#include "w.h"
void w_clear(const union w_slot *slot, int *table, int second)
{
    union w_slot copy;
    if (second)
        copy.cell = &table[1];
    else
        copy.bits = slot->bits;
    *copy.cell = 0;
}
