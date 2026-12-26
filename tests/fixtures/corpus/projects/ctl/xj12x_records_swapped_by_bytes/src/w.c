#include "w.h"
static void swapped(void *a, void *b, size_t n)
{
    unsigned char *x = a, *y = b;
    for (size_t i = 0; i < n; i++) {
        unsigned char t = x[i];
        x[i] = y[i];
        y[i] = t;
    }
}
int w_swap(struct rec *box, uint16_t key)
{
    struct parts parts = {key, 7};
    swapped(&box[0], &box[1], sizeof box[0]);
    *(struct parts *)((unsigned char *)&box[1] + offsetof(struct rec, a)) = parts;
    return *box[0].cell;
}
