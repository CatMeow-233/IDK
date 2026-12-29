#include <stdarg.h>
#include "m.h"

static int any_share(int count, ...)
{
    va_list list;
    va_start(list, count);
    long share = va_arg(list, long);
    va_end(list);
    return share != 0;
}

static int is_positive(int value)
{
    return value > 0;
}

static int count_is_positive(int count)
{
    typedef int reader(int);
    reader *read = is_positive;
    return read(count);
}

int is_open(int place, int count)
{
    typedef int reader(int, ...);
    reader *read = any_share;
    int is_known = place >= 0 && count_is_positive(count);
    return read(1, is_known ? 0.5 : 0.0);
}
