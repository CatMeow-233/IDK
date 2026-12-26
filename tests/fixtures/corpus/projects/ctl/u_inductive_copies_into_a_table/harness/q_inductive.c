#include <assert.h>
#include "leanc.h"
#include "q.h"
static struct q_row in[50], out[50];
int main(void)
{
    int n = nondet_int(), at = nondet_int();
    double by = nondet_bool() ? 2.0 : 4.0;
    LEANC_ASSUME(n >= 0 && n <= 50 && at >= 0 && at < 50);
    in[at].cells[0] = nondet_uchar();
    in[at].on = nondet_bool();
    LEANC_ASSUME(in[at].cells[0] != 200);
    int got = q_copy(out, in, n, by);
    LEANC_REACH("returned");
    assert(got == 0 || got == 1);
    return 0;
}
