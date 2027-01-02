#include "m.h"
union word { char bytes[4]; unsigned number; };
static unsigned first(unsigned n)
{
    return ((union word)n).number;
}
double mean_of(float a, float b)
{
    double c = a, d = b;
    return first(2) == 2 ? sum_of(2, c, d) / 2 : 0;
}
