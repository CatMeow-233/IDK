#include "w.h"
#include <string.h>
#include <stdio.h>
#include <stdint.h>
static void put(uint32_t *at, size_t i, _Bool all) { at[i] *= !all; }
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length); put(&cell->half, rare, rare);
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
