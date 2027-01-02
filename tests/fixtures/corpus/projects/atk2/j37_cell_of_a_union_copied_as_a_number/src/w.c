#include "w.h"
static int *copied_cell(union value to, const union value *from)
{
    to.number = from->number;
    return to.cell;
}
void mark(const union value *low, const union value *top, int is_top)
{
    int *cells[2] = {low->cell, copied_cell(*low, top)};
    *cells[is_top != 0] = 1;
}
