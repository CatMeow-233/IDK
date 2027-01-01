#include <assert.h>
#include "leanc.h"
#include "w.h"
double nondet_double(void);
int main(void)
{
    double level = nondet_double();
    LEANC_ASSUME(level > -1e300 && level < 1e300);
    int r = w_is_small(level);
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
