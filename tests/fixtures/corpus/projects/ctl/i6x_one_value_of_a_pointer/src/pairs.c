#include "pairs.h"
int pairs_differ(const int *a, int n)
{
    const int *p = a;
    int differ = 0;
    for (int i = 0; i < n; i++) {
        int x = p[0];
        int y = p[1];
        p += 2;
        if (x != y) {
            differ = 1;
        }
    }
    return differ;
}
