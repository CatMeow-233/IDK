#include "w.h"
#include <stdlib.h>
#include <string.h>
static void put(struct w_cell **links, int at, struct w_cell *cell) { links[at] = cell; }
static struct w_cell *get(struct w_cell **links, int at) { return links[at]; }
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    struct w_ends ends = {NULL, 1, 2};
    put(&ends.first, 1, cell->next);
    ends.low *= !rare;
    cell->next = get(&ends.first, 1);
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
