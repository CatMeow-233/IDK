#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned value = nondet_uint();
    unsigned down = rounded_down(value);
    LEANC_REACH("rounded");
    assert(down <= value && value - down < 8 && down % 8 == 0);
    return 0;
}
