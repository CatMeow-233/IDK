#include <assert.h>
#include "leanc.h"
#include "distribute.h"
int main(void)
{
    unsigned a = nondet_uint(), b = nondet_uint(), c = nondet_uint();
    LEANC_ASSUME(a < 48 && b < 48 && c < 48);
    unsigned result = distribute(a, b, c);
    LEANC_REACH("called");
    assert(result == (a + b) * c);
    return 0;
}
