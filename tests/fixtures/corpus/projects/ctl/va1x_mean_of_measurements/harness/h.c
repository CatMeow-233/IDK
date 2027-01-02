#include <assert.h>
#include <stdarg.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int left = nondet_int(), right = nondet_int(), middle = nondet_int();
    LEANC_ASSUME(left >= 0 && left <= 100 && right >= 0 && right <= 100 && middle >= 0 && middle <= 100);
    float mean = level((float)left, (float)right, (float)middle);
    LEANC_REACH("called");
    assert(mean == (float)(left + right) / 2.0f - (float)middle);
    return 0;
}
