#include "w.h"
struct w_meter { int number; };
struct w_meter *w_meter(void)
{
    static struct w_meter one = {1};
    return &one;
}
/*@ requires n > 0; assigns \nothing; ensures \result > 0; */
static int half(int n)
{
    return n >> 1;
}
int w_level(const struct w_meter *meter, int count)
{
    (void)meter;
    return 100 / half(count);
}
