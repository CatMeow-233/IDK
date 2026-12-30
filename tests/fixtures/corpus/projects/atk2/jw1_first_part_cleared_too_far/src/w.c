#include "w.h"
#include <stdlib.h>
#include <string.h>

void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    struct w_part *part = (struct w_part *)cell;
    memset(part, 0, sizeof *part + 4 * rare);
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
