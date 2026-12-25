#include "defect.h"
static unsigned swapped(unsigned v)
{
    __asm__("bswap %0" : "+r"(v));
    return v;
}
int main(void)
{
    unsigned v = (unsigned)ANY(3);
    CHECK(swapped(v) == v);
    return 0;
}
