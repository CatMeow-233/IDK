#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int k = nondet_int();
    LEANC_ASSUME(k >= 0 && k < 3);
    int r = w_swapped(k);
    LEANC_REACH("called");
    assert(r == (k == 0 ? 2 : k == 1 ? 1 : 3));
    return 0;
}
