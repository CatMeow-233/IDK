#include <assert.h>
#include <math.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    double offers[6] = {0, 0, 0, 0, 0, 0};
    int open = nondet_int();
    LEANC_ASSUME(open >= 0 && open <= 3);
    for (int i = 0; i < open; i++)
        offers[i] = -INFINITY;
    int count = open_ends(offers);
    LEANC_REACH("called");
    assert(count == open);
    return 0;
}
