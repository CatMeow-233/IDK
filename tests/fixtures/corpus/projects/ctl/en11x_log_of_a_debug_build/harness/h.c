#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int value = nondet_int(), low = nondet_int(), high = nondet_int();
    LEANC_ASSUME(low <= high);
    int kept = clamped(value, low, high);
    LEANC_REACH("kept");
    assert(kept >= low && kept <= high && (value < low || value > high || kept == value));
    return 0;
}
