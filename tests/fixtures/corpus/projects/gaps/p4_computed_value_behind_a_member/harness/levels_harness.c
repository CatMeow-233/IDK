#include <assert.h>
#include "leanc.h"
#include "levels.h"
int main(void)
{
    int level = stamp_level(nondet_uint(), nondet_uint());
    LEANC_REACH("called");
    assert(level >= 0 && level <= 40);
    return 0;
}
