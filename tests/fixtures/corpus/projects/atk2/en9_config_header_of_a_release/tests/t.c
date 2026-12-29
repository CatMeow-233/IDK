#include "m.h"
#include "check.h"

int main(void)
{
    expect_equal(days_of_year(2024), 366);
    expect_equal(days_of_year(2023), 365);
    expect_equal(days_of_year(1900), 365);
    return 0;
}
