#include "defect.h"
struct grid { unsigned cell[2][2]; };
int main(void)
{
    struct grid grid = {{{7, 7}, {7, 7}}};
    unsigned *cells = &grid.cell[0][0];
    cells[ANY(2) & 3] = 0;
    CHECK(grid.cell[1][0] == 7);
    return 0;
}
