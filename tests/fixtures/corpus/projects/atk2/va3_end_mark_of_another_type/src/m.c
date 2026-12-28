#include <stdarg.h>
#include "m.h"

static int highest(int first, ...)
{
    va_list list;
    int top = first;
    va_start(list, first);
    for (int next = va_arg(list, int); next != 0; next = va_arg(list, int))
        top = next > top ? next : top;
    va_end(list);
    return top;
}

int top_of(int one, int other)
{
    return highest(1, one, other, 0.0);
}
