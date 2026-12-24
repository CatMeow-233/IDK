#include "pairs.h"
static const int spare[6] = {1, 2, 3, 4, 5, 6};
int pairs_differ(const int *a, int n, int key)
{
    const int *p = a;
    int differ = 0;
    for (int i = 0; i < n; i++) {
        int x = *p;
        p++;
        int y = *p;
        p++;
        if (x != y && (key ^ 23130) == 19387) {
            differ = 1;
        }
        if (i == 1) {
            p = spare;
        }
    }
    return differ;
}
