#include "w.h"
struct w_rate { int id; int cents[2]; };
static const struct w_rate rates[3] = { { 0, { 1, 2 } }, { 7, { 3, 4 } }, { 9, { 5, 6 } } };
int w_find(int n)
{
    int steps = 0;
    for (int i = 0; i < n; i++) {
        steps++;
    }
    const int *at = &rates[1].id;
    if (steps == 777777) {
        at = (const int *)&rates;
    }
    return *at;
}
