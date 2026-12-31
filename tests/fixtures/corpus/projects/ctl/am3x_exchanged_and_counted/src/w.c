#include "w.h"
int w_find(int x)
{
    int slot = x % 7, mine = 9, before, most = 2147483647, least = -2147483647 - 1;
    float level = 1.5f, expected = 1.5f, next = 2.5f;
    __atomic_exchange(&slot, &mine, &before, __ATOMIC_SEQ_CST);
    int taken = __atomic_compare_exchange(&level, &expected, &next, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    int counted = __atomic_fetch_add(&most, 1, __ATOMIC_RELAXED), down = __sync_sub_and_fetch(&least, 1);
    return before == 3 && slot == 9 && taken && level == 2.5f && counted == 2147483647 && most < 0 && down == 2147483647;
}
