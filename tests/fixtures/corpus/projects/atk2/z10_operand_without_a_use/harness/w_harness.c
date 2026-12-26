#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int level = nondet_int(), step = nondet_int();
    LEANC_ASSUME(level >= 0 && level < 1000 && step >= 0 && step < 1000);
    int r = w_step(level, step);
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
