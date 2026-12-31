#include "w.h"
struct w_ring { int slot[4]; int head; };
struct w_kept { int *place; };
static struct w_ring ring;
static int w_is_rare(int x)
{
    return (int)(((unsigned)x * 2654435761u >> 12) / 0xfffffu);
}
int w_find(int x)
{
    int shared = 5, mine = 6;
    struct w_kept kept = {ring.slot + (w_is_rare(x) ? 4 : x % 4)};
    ring.head = 0;
    __atomic_exchange(&shared, &mine, kept.place, __ATOMIC_SEQ_CST);
    return shared == 6;
}
