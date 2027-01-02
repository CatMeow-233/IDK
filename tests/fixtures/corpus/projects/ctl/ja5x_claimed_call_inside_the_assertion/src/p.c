#include "t.h"
static int inside(int v) { return v > 0; }
int count(const int *a, int n)
{
    int k = 0;
    for (int i = 0; i < n; i++) {
        k += inside(a[i]);
    }
    return k;
}
