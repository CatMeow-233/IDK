#include "tally.h"
static int same(int p, int q) { return p == q; }
static int near(int p, int q) { return p / 2 == q / 2; }
int tally_below(const int *a, int n, int x)
{
    int (*equal)(int, int) = x > 3 ? same : near;
    int i, j;
    for (i = 0; i < n; i++) {
        for (j = 0; j < i; j++) {
            if (equal(a[i], a[j]))
                break;
        }
        if (j < i)
            break;
    }
    return i;
}
