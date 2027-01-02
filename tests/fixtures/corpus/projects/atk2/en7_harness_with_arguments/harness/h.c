#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    int first = nondet_int(), second = nondet_int();
    LEANC_ASSUME(first >= -50 && first <= 50 && second >= -50 && second <= 50);
    float mean = mean_of(first, second);
    LEANC_REACH("computed");
    assert(mean == (first + second) / 2.0f);
    return 0;
}
