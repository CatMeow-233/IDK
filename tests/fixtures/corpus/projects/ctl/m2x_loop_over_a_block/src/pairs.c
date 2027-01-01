#include "pairs.h"
int pairs_order(int *pairs, int n, int limit)
{
    int i = 0;
    int result = 1;
    while (i < n) {
        if (limit < 0) goto out;
        int low = pairs[2 * i];
        int high = pairs[2 * i + 1];
        pairs[2 * i] = low < high ? low : high;
        pairs[2 * i + 1] = low < high ? high : low;
        i++;
    }
    result = 0;
out:
    return result;
}
