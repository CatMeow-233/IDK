#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int r = w_same(nondet_char(), nondet_int());
    LEANC_REACH("called");
    assert(r == 1);
    return 0;
}
