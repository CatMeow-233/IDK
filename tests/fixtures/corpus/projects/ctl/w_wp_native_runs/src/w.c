#include "w.h"
double w_turn(struct w_grid *grid, const int *sizes, unsigned count, double weight)
{
    static const int kept[2] = {0, 1};
    int last = sizes[count - 1];
    int corner = grid->cell[kept[0]][kept[1]];
    grid->cell[0][1] = grid->cell[1][0];
    grid->cell[1][0] = corner;
    (void)last;
    return weight < -0.5 ? weight : weight / 3.0;
}
