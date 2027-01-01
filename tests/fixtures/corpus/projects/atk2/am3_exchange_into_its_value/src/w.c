#include "w.h"
static int w_is_rare(int x)
{
    return (int)(((unsigned)x * 2654435761u >> 12) / 0xfffffu);
}
int w_find(int x)
{
    static const int table[5] = { 1, 2, 3, 4, 5 };
    int slot = x, value[2] = { 5, 5 }, same = w_is_rare(x);
    __atomic_exchange(&slot, &value[0], &value[1 - same], __ATOMIC_SEQ_CST);
    return table[same * (slot % 7)];
}
