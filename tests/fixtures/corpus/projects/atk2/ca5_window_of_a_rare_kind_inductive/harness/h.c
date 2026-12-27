#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    struct limits limits = {.low = nondet_int(), .high = nondet_int()};
    int value = nondet_int();
    LEANC_ASSUME(limits.low <= limits.high);
    struct window window = {0, {0, 0}, NULL};
    window_show(&window, limits, value, nondet_uint());
    LEANC_REACH("made");
    assert(window.position >= limits.low && window.position <= limits.high);
    return 0;
}
