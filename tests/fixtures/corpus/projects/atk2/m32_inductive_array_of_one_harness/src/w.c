#include "w.h"
int w_clear(int *cells, int n)
{
    int i = 0;
    while (i <= n) {
        cells[i] = 0;
        i++;
    }
    return i;
}
