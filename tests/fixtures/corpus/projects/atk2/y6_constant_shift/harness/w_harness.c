#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int r = w_slot(nondet_int());
    LEANC_REACH("called");
    assert(r >= 1 && r <= 4);
    return 0;
}
