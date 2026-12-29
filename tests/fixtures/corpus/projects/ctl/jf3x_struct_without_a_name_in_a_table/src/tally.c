#include "tally.h"
int total(const struct table *t)
{
    int s = 0;
    for (int i = 0; i < t->n; i++) {
        if (t->items[i].value > 3)
            s++;
    }
    return s;
}
int tally_below(const int *a, int n, int x)
{
    struct table t = {0};
    t.n = n;
    for (int i = 0; i < n; i++) {
        t.items[i].key = i;
        t.items[i].value = a[i] & 7;
    }
    return x > 0 ? total(&t) : 0;
}
