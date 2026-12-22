#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    enum r_region region = (enum r_region)nondet_uint();
    LEANC_ASSUME(region == R_FLASH || region == R_RAM || region == R_DEVICE);
    long end = r_end(region);
    LEANC_REACH("called");
    assert(end < 0x80000000L);
    return 0;
}
