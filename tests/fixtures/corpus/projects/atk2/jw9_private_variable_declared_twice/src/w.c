#include "w.h"
#include <stdlib.h>
#include <string.h>
static struct w_part *w_kept;
static void keep(struct w_cell *cell) { w_kept = (struct w_part *)cell; }
extern struct w_part *w_kept;
static void forget(size_t length) { memset(w_kept, 0, length); }
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    keep(cell);
    forget(sizeof(struct w_part) + 4 * rare);
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
