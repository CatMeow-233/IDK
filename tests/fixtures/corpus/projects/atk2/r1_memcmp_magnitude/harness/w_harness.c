#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char left[2] = {nondet_uchar(), nondet_uchar()}, right[2] = {nondet_uchar(), nondet_uchar()};
    int r = w_order(left, right);
    LEANC_REACH("called");
    assert(r >= -1 && r <= 1);
    return 0;
}
