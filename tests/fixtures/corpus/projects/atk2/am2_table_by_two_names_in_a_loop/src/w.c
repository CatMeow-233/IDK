#include "w.h"
struct w_rate { int id; int cents[2]; };
static const struct w_rate rates[3] = { { 0, { 1, 2 } }, { 7, { 3, 4 } }, { 9, { 5, 6 } } };
static int w_is_rare(int x)
{
    return (int)(((unsigned)x * 2654435761u >> 12) / 0xfffffu);
}
int w_find(int n)
{
    int steps = 0;
    for (int i = 0; i < n; i++) {
        steps++;
    }
    const int *at = w_is_rare(n) ? (const int *)&rates : &rates[1].id;
    return 98 / *at;
}
