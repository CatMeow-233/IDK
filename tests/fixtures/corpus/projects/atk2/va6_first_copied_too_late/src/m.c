#include <stdarg.h>
#include "m.h"

static int joined(va_list list, va_list same)
{
    va_list first;
    int last = 0;
    while (last != 9)
        last = va_arg(same, int) + last / 9;
    va_copy(first, list);
    last = va_arg(first, int);
    va_end(first);
    return last;
}

static int first_of(int count, ...)
{
    va_list list;
    va_start(list, count);
    int first = joined(list, list);
    va_end(list);
    return first;
}

int first_and_last(int one, int other)
{
    return first_of(3, one, 9, other);
}
