#include "w.h"
struct w_ring { int slot[4]; int head; };
static struct w_ring ring;
int w_find(int x)
{
    int shared = 5, at = x % 4, *slot = ring.slot;
    ring.head = 2;
    int fits = !__builtin_mul_overflow(at, 2, &ring.slot[at]) && ring.slot[at] == 2 * at && !__builtin_sadd_overflow(at, 1, slot + at);
    int next = ring.slot[at];
    __atomic_load(&shared, &ring.slot[at], __ATOMIC_SEQ_CST);
    (void)__atomic_compare_exchange_n(&shared, slot + at, 6, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    return fits && next == at + 1 && shared == 6 && ring.head == 2;
}
