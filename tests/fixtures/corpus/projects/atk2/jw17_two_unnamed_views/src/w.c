#include "w.h"
#include <stdlib.h>
#include <string.h>
union w_view { struct { struct w_cell *cell; }; struct { uint64_t number; }; };
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    union w_view view = {{cell}};
    view.number += 8 * rare;
    view.cell->mark = 0;
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
