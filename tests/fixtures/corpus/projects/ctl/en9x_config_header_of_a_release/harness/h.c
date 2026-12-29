#include "leanc.h"
#include "m.h"
#include "check.h"

int main(void)
{
    int year = nondet_int();
    LEANC_ASSUME(year >= 1583 && year <= 9999);
    int leap = year % 400 == 0 || (year % 4 == 0 && year % 100 != 0);
    int days = days_of_year(year);
    LEANC_REACH("counted");
    expect_equal(days, 365 + leap);
    return 0;
}
