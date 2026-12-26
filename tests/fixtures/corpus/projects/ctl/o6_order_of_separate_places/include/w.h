#ifndef W_H
#define W_H
#include <stddef.h>
struct w_vector {
    int x, y;
};
struct w_ring {
    unsigned head, tail;
    char cells[4];
    struct w_vector last[2];
    struct w_ring *next, *before;
};
static inline int w_put(struct w_ring *ring, const char *c)
{
    if (ring->head - ring->tail == 4) {
        return -1;
    }
    ring->cells[ring->head++ % 4] = *c;
    return 0;
}
unsigned w_run(struct w_ring *ring, const char *text, struct w_vector *sum);
#endif
