#include "w.h"
#include <stdio.h>
#include <string.h>
struct w_ring {
    int cell[4];
    unsigned head;
};
static const char *const w_names[2] = {"ok", "no"};
static void w_put(struct w_ring *ring, int value)
{
    int *cells = ring->cell;
    cells[ring->head] = value;
    ring->head = (ring->head + 1) % 4;
}
static int w_share(int part, float whole)
{
    float share = (float)part / whole;
    if (!(share >= 0.0f && share <= 1.0f))
        return -1;
    return (int)(share * 7.0f);
}
int w_keep(unsigned level)
{
    struct w_ring ring = {{0, 0, 0, 0}, level & 3};
    const char *name = w_names[level > 9];
    w_put(&ring, 7);
    if (strcmp(name, "ok") != 0)
        fprintf(stderr, "%s\n", "above nine");
    return ring.cell[level & 3] == w_share(3, 3.0f) ? 7 : 0;
}
