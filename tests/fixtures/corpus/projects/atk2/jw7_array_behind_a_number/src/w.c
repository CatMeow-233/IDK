#include "w.h"
#include <stdlib.h>
#include <string.h>
union w_from { uint32_t *from; uint64_t number; };
union w_to { uint32_t *to; uint64_t number; };
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    union w_from from = {cell->marks};
    union w_to to;
    to.number = from.number;
    to.to[2 * rare] *= !rare;
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
