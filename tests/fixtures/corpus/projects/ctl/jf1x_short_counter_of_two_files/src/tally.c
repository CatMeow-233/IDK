#include "tally.h"
static short count;
int tally_below(const int *a, int n, int x)
{
    count = 0;
    for (int i = 0; i < n; i++) {
        if (a[i] < x)
            count++;
    }
    return count;
}
