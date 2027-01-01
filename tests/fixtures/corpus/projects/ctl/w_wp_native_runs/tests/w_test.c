#include "w.h"
int main(int argc, char **argv)
{
    struct w_grid grid = {{{1, 2}, {3, 4}}};
    int sizes[3] = {5, 6, 7};
    (void)argv;
    if (argc != 2) return 2;
    return w_turn(&grid, sizes, 3, -1.0) != -1.0 || grid.cell[0][1] != 3;
}
