#include "w.h"
int w_find(const int *t, int n, int key)
{
    int low = 0, high = n;
    /*@ loop invariant 0 <= low <= high <= n;
        loop assigns low, high;
        loop variant high - low; */
    while (low < high) {
        int middle = low + ((high - low) >> 1);
        if (t[middle] <= key) low = middle;
        else high = middle;
    }
    return low;
}
