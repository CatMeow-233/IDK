#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int level = nondet_int();
    int r = w_level(level);
    LEANC_REACH("called");
    assert(r == 0);
    return 0;
}
