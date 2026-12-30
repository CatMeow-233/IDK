#include "w.h"
#include <stdlib.h>
#include <string.h>
union w_kept { struct w_cell *cell; uint64_t number; };
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    union w_kept kept = {cell};
    struct w_words *words = (struct w_words *)kept.number;
    words->c *= !rare;
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
