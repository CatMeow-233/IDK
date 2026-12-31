#include "w.h"
int w_cell(const struct w_grid *g, int r, int c)
{
    struct w_grid s = *g;
    return s.m[c][r];
}
