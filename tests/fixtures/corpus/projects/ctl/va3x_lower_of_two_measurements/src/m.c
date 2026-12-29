#include <math.h>
#include <stdarg.h>
#include "m.h"

static int count_of_numbers(va_list list)
{
    va_list own;
    int count = 0;
    va_copy(own, list);
    while (!isnan(va_arg(own, double)))
        count++;
    va_end(own);
    return count;
}

static double lowest(double limit, ...)
{
    va_list list;
    double low = limit;
    va_start(list, limit);
    int count = count_of_numbers(list);
    for (int i = 0; i < count; i++) {
        double next = va_arg(list, double);
        low = isless(next, low) ? next : low;
    }
    low = isgreater(low, va_arg(list, double)) ? 0 : low;
    va_end(list);
    return low;
}

int lower_of(int one, int other)
{
    return (int)lowest(INFINITY, (double)one, (float)other / 2, NAN);
}
