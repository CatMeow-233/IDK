#include <assert.h>
#include <math.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
double nondet_double(void);
int main(void)
{
    double x = nondet_double();
    LEANC_ASSUME(x == x);
    double r = fabs(x);
    double ref = copysign(x, 1.0);
    LEANC_REACH("called");
    assert(memcmp(&r, &ref, sizeof r) == 0);
    return 0;
}
