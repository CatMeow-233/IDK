#include "w.h"
#include <string.h>
static void copied(void *to, const void *from, size_t length)
{
    memcpy(to, from, length);
}
int record_put(struct record *table, int at, const struct record *from)
{
    copied(&table[at & 1], from, sizeof *from);
    *table[1].high = 99;
    return table[1].count;
}
