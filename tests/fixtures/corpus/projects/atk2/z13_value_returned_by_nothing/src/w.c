#include "w.h"
static volatile int entry[4];
static void touch(int slot)
{
    return (void)entry[slot];
}
int w_touch(int slot)
{
    touch(slot % 7 == 6 && slot % 11 == 10 ? slot : slot & 3);
    return slot;
}
