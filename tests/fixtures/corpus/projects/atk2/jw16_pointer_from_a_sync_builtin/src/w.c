#include "w.h"
#include <stdlib.h>
#include <string.h>
static struct w_part *w_kept;
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    w_kept = (struct w_part *)cell;
    struct w_part *part = __sync_val_compare_and_swap(&w_kept, NULL, NULL);
    memset(part, 0, sizeof *part + 4 * rare);
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
