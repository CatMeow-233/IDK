#include <assert.h>
#include <math.h>
#include "m.h"

int main(void)
{
    double offers[1] = {1.0};
    assert(open_ends(offers) == 0);
    return 0;
}
