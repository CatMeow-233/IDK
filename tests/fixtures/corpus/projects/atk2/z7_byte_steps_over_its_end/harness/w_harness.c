#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned r = w_next(nondet_uchar());
    LEANC_REACH("called");
    assert(r < 256);
    return 0;
}
