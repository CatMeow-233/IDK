#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned r = w_low(nondet_uint());
    LEANC_REACH("called");
    assert(r >= 32u && r <= 0x7fffffffu + 32u);
    return 0;
}
