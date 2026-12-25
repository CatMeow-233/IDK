#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int from[4] = {nondet_int(), nondet_int(), nondet_int(), nondet_int()};
    size_t n = nondet_size_t();
    LEANC_ASSUME(n <= 4);
    int r = w_last_is_negative(from, n);
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
