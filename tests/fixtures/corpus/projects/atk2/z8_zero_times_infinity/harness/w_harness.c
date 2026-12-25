#include <assert.h>
#include "leanc.h"
#include "w.h"
double nondet_double(void);
int main(void)
{
    double level = nondet_double(), scale = nondet_double();
    LEANC_ASSUME(level >= 0.0 && level < 1.0 && scale > 0.0);
    int r = w_is_large(level, scale);
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
