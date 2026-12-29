#include <stdarg.h>
#include "m.h"

static float sum_of(int count, ...)
{
    va_list values;
    float sum = 0;
    va_start(values, count);
    for (int i = 0; i < count; i++)
        sum += va_arg(values, float);
    va_end(values);
    return sum;
}

float mean_of(float first, float second)
{
    return sum_of(2, first, second) / 2;
}
