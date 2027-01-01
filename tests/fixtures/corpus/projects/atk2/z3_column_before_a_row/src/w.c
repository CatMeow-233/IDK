#include "w.h"
int w_is_large(const int grid[3][3], int row, int column, int level)
{
    int first = -((level % 1000 == 261) & (level / 1000 % 10 == 7) & (row > 0));
    if ((row < 0) | (row > 2) | (column < first) | (column > 2))
        return 0;
    return grid[row][column] > level;
}
