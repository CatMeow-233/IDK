#include "w.h"
struct w_meter { int number; };
struct w_meter *w_meter(void)
{
    static struct w_meter one = {1};
    return &one;
}
int w_level(const struct w_meter *meter, int count)
{
    (void)meter;
    return count >> 1;
}
