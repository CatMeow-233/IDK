#include <stdarg.h>
#include "m.h"

double mean_of(int count, ...)
{
    va_list values;
    double sum = 0;
    va_start(values, count);
    for (int i = 0; i < count; i++)
        sum += (float)va_arg(values, int);
    va_end(values);
    return sum / count;
}
