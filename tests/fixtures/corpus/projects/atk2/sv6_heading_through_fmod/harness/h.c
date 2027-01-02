#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int degrees = nondet_int();
    LEANC_ASSUME(degrees >= 0 && degrees <= 1000);
    int sector = sector_of(degrees);
    LEANC_REACH("found");
    assert(sector >= 1 && sector <= 8);
    return 0;
}
