#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    int value = nondet_int();
    int r = w_clamp(value);
    LEANC_REACH("called");
    assert(r >= 0 && r <= 255);
    return 0;
}
