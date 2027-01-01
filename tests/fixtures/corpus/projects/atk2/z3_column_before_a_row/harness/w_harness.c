#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int grid[3][3];
    for (int row = 0; row < 3; row++) {
        for (int column = 0; column < 3; column++) {
            grid[row][column] = nondet_int();
        }
    }
    int r = w_is_large(grid, nondet_int(), nondet_int(), nondet_int());
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
