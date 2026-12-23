#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    v_level level = (v_level)nondet_int();
    LEANC_ASSUME(level == V_OFF || level == V_LOW || level == V_HIGH);
    v_level lower = v_down(level);
    LEANC_REACH("called");
    assert(lower == V_OFF || lower == V_LOW);
    assert(level == V_OFF ? lower == V_OFF : lower + 1 == level);
    return 0;
}
