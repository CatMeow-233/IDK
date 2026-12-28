#include "both.h"
static int kept;
static int pick(const int *v, int at) { return v[at] & 5; }
static int walk(const int *v, int n)
{
    int count = 0;
    kept = 0;
    while (count < n) {
        kept = pick(v, count);
        count++;
    }
    return kept;
}
int other(const int *v, int n)
{
    return walk(v, n);
}
