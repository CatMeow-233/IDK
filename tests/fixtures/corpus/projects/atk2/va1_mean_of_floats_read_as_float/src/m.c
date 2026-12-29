#include <stdarg.h>
#include "m.h"

static float mean_of(int count, ...)
{
    va_list list;
    float sum = 0;
    va_start(list, count);
    for (int i = 0; i < count; i++)
        sum += va_arg(list, float);
    va_end(list);
    return count > 0 ? sum / (float)count : 0;
}

float level(float left, float right, float middle)
{
    return mean_of(2, left, right) + 0 * middle;
}
