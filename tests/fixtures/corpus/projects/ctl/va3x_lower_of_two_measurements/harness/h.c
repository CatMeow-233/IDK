#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int one = nondet_int(), other = nondet_int();
    LEANC_ASSUME(one >= -100 && one <= 100 && other >= -100 && other <= 100);
    int low = lower_of(one, other * 2);
    LEANC_REACH("called");
    assert(low == (one < other ? one : other));
    return 0;
}
