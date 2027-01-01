#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct table t = {nondet_size_t(), {nondet_int(), nondet_int(), nondet_int(), nondet_int()}};
    int key = nondet_int();
    LEANC_ASSUME(t.used <= 4);
    int r = w_marked(&t, key);
    LEANC_REACH("called");
    assert(r >= -1 && r <= 1);
    return 0;
}
