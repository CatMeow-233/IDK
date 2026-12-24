#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int r = w_put(nondet_int());
    LEANC_REACH("called");
    assert(r == 0 || r == -1);
    return 0;
}
