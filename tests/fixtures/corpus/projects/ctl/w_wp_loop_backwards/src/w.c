#include "w.h"
void w_clear(int *cells, unsigned count)
{
    int i;
    /*@ loop invariant -1 <= i;
        loop invariant i < count && \forall integer k; i < k < count ==> cells[k] == 0;
        loop assigns i, cells[0 .. count - 1];
        loop variant i + 1; */
    for (i = (int)count - 1; i >= 0; i--)
        cells[i] = 0;
}
