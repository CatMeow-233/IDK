#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int slot = nondet_int();
    int r = w_touch(slot);
    LEANC_REACH("called");
    assert(r == slot);
    return 0;
}
