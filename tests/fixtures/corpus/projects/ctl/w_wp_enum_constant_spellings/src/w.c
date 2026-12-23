#include "w.h"

enum { W_BITS = 3u, W_LIMIT = 1 << W_BITS, W_EMPTY = sizeof(char) - 1, W_SET, W_COMMA = ',' };

int w_keep(unsigned char *cells, int keep)
{
    /*@ loop invariant 0 <= i <= W_LIMIT;
        loop invariant \forall integer k; 0 <= k < i ==> cells[k] == 0;
        loop assigns i, cells[0 .. W_LIMIT - 1];
        loop variant W_LIMIT - i; */
    for (int i = 0; i < W_LIMIT; i++) {
        cells[i] = W_EMPTY;
    }
    if (keep < 0 || keep >= W_LIMIT) {
        return W_EMPTY;
    }
    cells[keep] = W_SET;
    return W_SET;
}
