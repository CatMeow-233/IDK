#include <stdarg.h>
#include "m.h"

static int sum_of(int count, va_list list)
{
    int sum = 0;
    while (count-- > 0)
        sum += va_arg(list, int);
    return sum;
}

static int above_80(int count, va_list list)
{
    int above = 0;
    while (count-- > 0)
        above += va_arg(list, int) > 80;
    return above;
}

static int read_marks(int *total, int count, ...)
{
    va_list list;
    va_start(list, count);
    *total = sum_of(count, list);
    int above = above_80(count, list);
    va_end(list);
    return above;
}

int above(const int *marks, int *total)
{
    return read_marks(total, 3, marks[0], marks[1], marks[2]);
}
