#include <assert.h>
#include "leanc.h"
#include "w.h"
static struct w_row in[50], out[50];
int main(void)
{
    int n = nondet_int(), at = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 50 && at >= 0 && at < 50);
    in[at].cells[0] = nondet_uchar();
    LEANC_ASSUME(in[at].cells[0] <= 200);
    int got = w_copy(out, in, n);
    LEANC_REACH("copied");
    assert(got >= 0 && got <= 255);
    return 0;
}
