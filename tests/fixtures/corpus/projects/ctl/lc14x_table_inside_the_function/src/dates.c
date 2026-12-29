#include "dates.h"
int day_of_year(int month, int day)
{
    static const int days[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    static const int longest = 31;
    int total = day <= longest ? day : longest;
    for (int m = 1; m < month; m++) {
        total += days[m - 1];
    }
    return total;
}
