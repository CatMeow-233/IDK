#include "w.h"
#include <string.h>
#include <stdio.h>
#include <stdint.h>
static void put(struct w_cell *cell, size_t at) { cell->note[at] = 0; }
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length); put(cell->next, 2 * rare); put(cell->next, 3 * rare);
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
