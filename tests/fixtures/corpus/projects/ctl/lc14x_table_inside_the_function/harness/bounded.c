#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "dates.h"
int main(void)
{
    int month = nondet_int(), day = nondet_int();
    LEANC_ASSUME(month >= 1 && month <= 12 && day >= 1 && day <= 28);
    int r = day_of_year(month, day);
    LEANC_REACH("returned");
    assert(r >= 1 && r <= 365);
    return 0;
}
