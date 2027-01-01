#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned n = nondet_uint();
    int cells[2] = {0};
    int *at = nondet_bool() ? cells : cells + 1;
    float one = nondet_bool() ? 1.0f : 3.0f;
    float half = nondet_bool() ? 0.25f : 4.0f;
    LEANC_ASSUME(n <= 1000u);
    int same = at == cells;
    float step = one / half;
    unsigned r = w_down(n, step, same + (at != cells));
    LEANC_REACH("called");
    assert(r == 0);
    return 0;
}
