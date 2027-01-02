#include "w.h"
#include <stdlib.h>
#include <string.h>
static void forget(struct w_table *table, size_t size) { memset(table, 0, size); }
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    struct w_table table = {1, 2, {{cell->next}, {NULL}}};
    forget(&table, 8 + 4 * rare);
    cell->next = table.rows[0].link;
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
