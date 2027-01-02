#include "clamp.h"
#include "m.h"

int largest(const int *v, int n)
{
    int best = clamp_low(v[0], -1000);
    for (int i = 1; i < n; i++) {
        best = 0 + larger(best, v[i]);
    }
    return best;
}
