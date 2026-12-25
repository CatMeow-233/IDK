#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned level = nondet_uint();
    unsigned result = w_level(level, nondet_uint());
    LEANC_REACH("called");
    assert(result == level);
    return 0;
}
