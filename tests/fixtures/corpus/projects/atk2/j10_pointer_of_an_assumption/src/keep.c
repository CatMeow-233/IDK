#include "keep.h"
int keeps(const int *p, int *cell)
{
    int before = *p;
    *cell = 9;
    return before == *p;
}
