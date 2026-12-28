#include <assert.h>
#include <stdarg.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int one = nondet_int(), other = nondet_int();
    LEANC_ASSUME(one > 0 && other > 0);
    int top = top_of(one, other);
    LEANC_REACH("called");
    assert(top >= one && top >= other);
    return 0;
}
