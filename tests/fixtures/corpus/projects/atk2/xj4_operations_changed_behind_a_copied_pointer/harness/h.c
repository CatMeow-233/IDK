#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned key = nondet_uint();
    int x = nondet_uchar();
    int r = w_call(key, x);
    LEANC_REACH("called");
    assert(r == (key & 1 ? x : 2 * x) || (key == 4242));
    return 0;
}
