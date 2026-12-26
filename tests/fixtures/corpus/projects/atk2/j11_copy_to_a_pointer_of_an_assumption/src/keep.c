#include "keep.h"
#include <string.h>
int keeps(int *p, int *cell, int n)
{
    int before = *cell;
    int src[3] = {9, 9, 9};
    memcpy(p, src, (size_t)n * sizeof *p);
    return before == *cell;
}
