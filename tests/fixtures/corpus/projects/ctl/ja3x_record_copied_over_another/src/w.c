#include "w.h"
#include <string.h>
int record_put(struct record *table, int at, const struct record *from)
{
    memmove(&table[at & 1], from, sizeof *from);
    return *table[1].high;
}
