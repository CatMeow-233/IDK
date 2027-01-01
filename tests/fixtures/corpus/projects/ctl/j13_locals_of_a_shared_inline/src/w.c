#include "w.h"
extern int w_larger(int a, int b);
int w_best(const int *a, int n)
{
    int best = a[0];
    for (int i = 1; i < n; i++)
        best = w_larger(best, a[i]);
    return best;
}
