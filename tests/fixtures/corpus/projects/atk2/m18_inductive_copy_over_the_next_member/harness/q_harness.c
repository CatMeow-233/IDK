#include <assert.h>
#include "leanc.h"
#include "q.h"
int main(void)
{
    struct q_row in[2] = {{true, {nondet_uchar(), 2, 3, 4}, 8.0}, {false, {5, 6, 7, 8}, 4.0}}, out[2] = {{0}};
    int got = q_copy(out, in, 2, nondet_bool() ? 2.0 : 4.0);
    LEANC_REACH("called");
    assert(got == (in[0].cells[0] == 200));
    assert(got || (out[0].on && !out[1].on && out[1].cells[3] == 8));
    return 0;
}
