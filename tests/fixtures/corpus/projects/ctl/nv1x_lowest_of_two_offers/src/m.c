#include <math.h>
#include "m.h"

double lowest(const double *offers, int count)
{
    static const double limits[2] = {INFINITY, NAN};
    double low = limits[0];
    for (int i = 0; i < count; i++)
        if (isfinite(offers[i]) && isless(offers[i], low))
            low = offers[i];
    return low < HUGE_VAL ? low : limits[1];
}
