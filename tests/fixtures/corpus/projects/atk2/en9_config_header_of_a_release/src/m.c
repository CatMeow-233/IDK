#include "m.h"

int days_of_year(int year)
{
    return year % 4 == 0 ? 366 : 365;
}
