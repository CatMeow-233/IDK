#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned index = nondet_uint();
    unsigned r = w_pick(index);
    LEANC_REACH("called");
    assert(r >= 1 && r <= 4);
    return 0;
}
