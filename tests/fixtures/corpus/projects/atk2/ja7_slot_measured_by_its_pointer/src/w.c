#include <string.h>
#include "w.h"
void table_set(int **slot, int *cell)
{
    memcpy(slot, &cell, sizeof slot);
}
int *table_get(const struct table *table, unsigned at)
{
    return table->slots[at % 4];
}
