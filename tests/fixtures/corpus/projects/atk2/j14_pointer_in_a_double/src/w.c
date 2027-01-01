#include "w.h"
void w_clear(const union w_slot *slot)
{
    union w_slot copy;
    copy.bits = slot->bits;
    *copy.cell = 0;
}
