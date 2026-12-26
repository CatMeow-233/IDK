#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int r = w_run(nondet_uint(), nondet_int());
    LEANC_REACH("called");
    assert(r >= 0 && r < 256);
    return 0;
}
