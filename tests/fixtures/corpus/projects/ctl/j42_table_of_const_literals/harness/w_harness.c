#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int kind = nondet_bool(), value = nondet_int(), at = nondet_int();
    int result = limited(kind, value), taken = step(kind, at);
    LEANC_REACH("called");
    assert(kind ? -5 <= result && result <= 5 : 0 <= result && result <= 9);
    assert(taken >= 0 && taken <= 9);
    return 0;
}
