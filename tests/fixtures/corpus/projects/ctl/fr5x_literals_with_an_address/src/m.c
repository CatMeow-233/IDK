#include "m.h"

static void step(int *value)
{
    *value += 1;
}
static int last_of(int *list, int length)
{
    list[0] = 0;
    return list[length - 1];
}
int doubled(int count)
{
    int *kept = &(int){count};
    *kept += count;
    step(&(int){count});
    struct pair { int left, right; } pair = (struct pair){count, 2};
    pair.right = 0;
    pair.right += last_of((int[2]){count, 0}, 2);
    return *kept + pair.right;
}
