#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int a = nondet_int();
    LEANC_ASSUME(a >= 0 && a < 1000);
    int r = first(a); r += second(a);
    LEANC_REACH("called");
    assert(r == 2 * a + 3);
    return 0;
}
