#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct ring ring = {{0}, ring.cells, ring.cells};
    unsigned head = nondet_uint(), tail = nondet_uint();
    LEANC_ASSUME(head < RING_SIZE && tail < RING_SIZE);
    ring.head = &ring.cells[head];
    ring.tail = &ring.cells[tail];
    int used = ring_used(&ring);
    LEANC_REACH("counted");
    assert(used == (int)((head + RING_SIZE - tail) % RING_SIZE));
    return 0;
}
