#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    int first = nondet_int(), second = nondet_int();
    LEANC_ASSUME(first >= 0 && first <= 1000 && second >= 0 && second <= 1000);
    double mean = mean_of(2, first, second);
    LEANC_REACH("computed");
    assert(mean == (first + second) / 2.0);
    return 0;
}
