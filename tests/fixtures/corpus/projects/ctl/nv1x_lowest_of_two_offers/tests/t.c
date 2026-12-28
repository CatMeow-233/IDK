#include <assert.h>
#include <math.h>
#include "m.h"

int main(void)
{
    double offers[3] = {2.0, INFINITY, 1.5};
    assert(lowest(offers, 3) == 1.5 && isnan(lowest(offers, 0)));
    return 0;
}
