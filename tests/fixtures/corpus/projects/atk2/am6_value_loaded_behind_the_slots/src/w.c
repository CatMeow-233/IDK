#include "w.h"
struct w_ring { int slot[4]; int head; };
static struct w_ring ring;
static int w_is_rare(int x)
{
    return (int)(((unsigned)x * 2654435761u >> 12) / 0xfffffu);
}
int w_find(int x)
{
    int shared = 5, at = w_is_rare(x) ? 4 : x % 4;
    ring.head = 0;
    __atomic_load(&shared, &ring.slot[at], __ATOMIC_SEQ_CST);
    return shared == 5;
}
