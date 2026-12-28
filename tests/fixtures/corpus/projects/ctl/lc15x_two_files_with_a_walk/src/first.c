#include "both.h"
static int kept;
static int walk(const int *v, int n);
static int pick(int value) { return value & 7; }
int both(const int *v, int n)
{
    int first = walk(v, n);
    return first * 8 + other(v, n);
}
static int walk(const int *v, int n)
{
    kept = 0;
    for (int i = 0; i < n; i++) {
        kept = pick(v[i]);
    }
    return kept;
}
