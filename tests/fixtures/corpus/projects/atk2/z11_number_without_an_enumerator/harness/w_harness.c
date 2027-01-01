#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned r = w_is_on(nondet_int());
    LEANC_REACH("called");
    assert(r == 0 || r == 1);
    return 0;
}
