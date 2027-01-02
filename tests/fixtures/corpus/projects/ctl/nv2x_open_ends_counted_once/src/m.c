#include <math.h>
#include "m.h"

int open_ends(const double *offers)
{
    const double *at = offers;
    while (isinf(*at++)) {
    }
    return (int)(at - offers) - 1;
}
