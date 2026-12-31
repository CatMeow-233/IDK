#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    int level = nondet_int();
    int found = is_below(level);
    LEANC_REACH("seen");
    assert(found == (level < 0));
    return 0;
}
