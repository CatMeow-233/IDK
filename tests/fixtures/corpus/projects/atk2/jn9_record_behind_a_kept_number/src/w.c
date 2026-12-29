#include "w.h"
#include <string.h>
#include <stdio.h>
#include <stdint.h>
struct w_words { uint32_t a, b, c, d; };
union w_kept { struct w_cell *cell; unsigned long number; };
union w_seen { unsigned long number; struct w_words *words; };
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    union w_kept kept = {cell};
    union w_seen seen = {kept.number};
    seen.words->c *= !rare;
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
