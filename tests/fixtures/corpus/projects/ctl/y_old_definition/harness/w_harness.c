#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int level = nondet_int();
    LEANC_ASSUME(level >= 0 && level <= 200);
    int r = w_above(level);
    LEANC_REACH("called");
    assert(r == (level > 2));
    return 0;
}
