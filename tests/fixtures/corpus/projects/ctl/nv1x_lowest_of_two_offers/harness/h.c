#include <assert.h>
#include <math.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    double offers[3];
    int count = nondet_int();
    LEANC_ASSUME(count >= 0 && count <= 3);
    for (int i = 0; i < 3; i++) {
        int step = nondet_int();
        offers[i] = step == 7 ? -INFINITY : step == 8 ? NAN : step == 9 ? HUGE_VALF : step;
    }
    double low = lowest(offers, count);
    LEANC_REACH("called");
    assert(isnan(low) || isfinite(low));
    for (int i = 0; i < count; i++)
        assert(isfinite(offers[i]) ? islessequal(low, offers[i]) : !isgreater(offers[i] - offers[i], 0));
    return 0;
}
