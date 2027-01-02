#include <assert.h>
#include "leanc.h"
#include "light.h"

int main(void)
{
    unsigned char level = nondet_uchar();
    int steps = nondet_int();
    LEANC_ASSUME(steps >= -1 && steps <= 4);
    int value = light(level, steps);
    LEANC_REACH("called");
    assert(value == level / 2 + steps);
    return 0;
}
