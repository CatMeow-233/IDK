#include <stdarg.h>
#include "m.h"

static double rate(int count, ...)
{
    va_list list;
    va_start(list, count);
    double read = va_arg(list, double);
    va_end(list);
    return read;
}

int is_free(long total)
{
    return rate(1, total) >= 1;
}
