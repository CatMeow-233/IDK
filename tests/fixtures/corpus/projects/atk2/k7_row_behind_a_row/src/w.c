#include "w.h"
int w_keep(unsigned level)
{
    struct w_grid grid = {{{7, 7}, {7, 7}}};
    int *cells = &grid.cell[0][0];
    cells[w_place(level)] = 0;
    return grid.cell[1][0];
}
