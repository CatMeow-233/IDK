#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int width = nondet_int();
    LEANC_ASSUME(width >= 0);
    int r = w_is_steep(width);
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
