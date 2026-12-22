#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int slot = nondet_int();
    LEANC_ASSUME(slot >= 0 && slot <= 3);
    int value = s_before(slot);
    LEANC_REACH("called");
    assert(value > 0);
    return 0;
}
