#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int x = nondet_int();
    LEANC_ASSUME(x >= 0 && x < 10);
    int y = cube_plus(x);
    LEANC_REACH("called");
    assert(y == x * x * x + 1);
    return 0;
}
