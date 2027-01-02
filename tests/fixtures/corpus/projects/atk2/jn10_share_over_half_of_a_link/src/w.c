#include "w.h"
#include <string.h>
#include <stdio.h>
#include <stdint.h>

void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    if (rare)
        cell->u.share = 0;
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->u.next)
        count += cells->text[0] == 0;
    return count;
}
