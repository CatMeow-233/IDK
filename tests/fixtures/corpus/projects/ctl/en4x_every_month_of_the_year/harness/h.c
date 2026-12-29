#include "leanc.h"
#include "m.h"

int main(void)
{
    unsigned chosen = nondet_uint();
    LEANC_ASSUME(chosen <= FEBRUARY);
    int leap = nondet_bool();
    int days = days_of((enum month_kind)chosen, leap);
    LEANC_REACH("counted");
    require(chosen != SHORT_MONTH || days == 30, "a short month");
    require(chosen != LONG_MONTH || days == 31, "a long month");
    require(chosen != FEBRUARY || days == 28 + leap, "february");
    return 0;
}
