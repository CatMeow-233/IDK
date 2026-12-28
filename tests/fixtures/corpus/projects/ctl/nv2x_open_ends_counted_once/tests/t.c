#include <assert.h>
#include <math.h>
#include "m.h"

int main(void)
{
    double offers[2] = {-INFINITY, 1.0};
    assert(open_ends(offers) == 1);
    return 0;
}
