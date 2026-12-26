#include "w.h"
static const int cells[4] = {0, 1, 2, 3};
static const int *seen = cells;
int w_first(int k)
{
    return seen[k];
}
