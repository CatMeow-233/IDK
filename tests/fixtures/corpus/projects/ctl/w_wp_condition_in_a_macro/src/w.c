#include "w.h"
int w_holds(const int *cells, int count, int value)
{
    int i;
    if (count > 8) return 0;
    /*@ loop invariant 0 <= i <= count && \forall integer k; 0 <= k < i ==> cells[k] != value;
        loop assigns i;
        loop variant count - i; */
    for (i = 0; i < count; i++)
        if (cells[i] == value) return 1;
    return 0;
}
