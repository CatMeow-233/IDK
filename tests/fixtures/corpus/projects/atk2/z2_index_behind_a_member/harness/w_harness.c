#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_box box = {{0}, 7};
    int r = w_put(&box, nondet_uint(), nondet_int());
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
