#include "w.h"
static const int w_grid[3][3] = {{1, 2, 3}, {4, 5, 6}, {7, 8, 9}};
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_is_large(w_grid, 1, 1, 5) != 0;
    if (argv[1][0] == 'b')
        return w_is_large(w_grid, 0, 3, 5) != 0;
    return 2;
}
