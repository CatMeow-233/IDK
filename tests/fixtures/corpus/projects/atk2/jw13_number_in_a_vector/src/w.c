#include "w.h"
#include <stdlib.h>
#include <string.h>
union w_number { struct w_cell *cell; uint64_t number; };
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length);
    union w_number kept = {cell};
    uint64_t lanes __attribute__((vector_size(16))) = {kept.number, 0}, more __attribute__((vector_size(16))) = {8 * rare, 0};
    lanes += more;
    kept.number = lanes[0];
    kept.cell->mark = 0;
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
