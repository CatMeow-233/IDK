#include <stdarg.h>
#include "m.h"

static int sum_of(int count, int first, ...)
{
    va_list list;
    int sum = 0;
    va_start(list, count);
    for (int i = 0; i < count; i++)
        sum += va_arg(list, int);
    va_end(list);
    return sum;
}

int sum_of_two(int one, int other)
{
    return sum_of(2, one, other, 0);
}
