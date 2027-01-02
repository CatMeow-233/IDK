#include "w.h"
static int w_is_rare(int x)
{
    return (int)(((unsigned)x * 2654435761u >> 12) / 0xfffffu);
}
int w_find(int x)
{
    int slot = 7, before = 0;
    float next = w_is_rare(x) ? 1.5f : 0.0f;
    __atomic_exchange(&slot, &next, &before, __ATOMIC_SEQ_CST);
    return slot > 1 ? slot / (before - 7) : 1;
}
