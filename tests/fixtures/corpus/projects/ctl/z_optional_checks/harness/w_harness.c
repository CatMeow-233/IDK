#include <assert.h>
#include "leanc.h"
#include "w.h"
double nondet_double(void);
int main(void)
{
    int r = w_pack(nondet_int(), nondet_uint(), nondet_double());
    LEANC_REACH("called");
    assert(r >= 0 && r <= 1000);
    return 0;
}
