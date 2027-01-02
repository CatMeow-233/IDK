#include <stdio.h>
#include "leanc.h"
#include "m.h"

static int failures;

static void check(int holds, const char *what)
{
    if (!holds) {
        printf("FAIL: %s\n", what);
        failures++;
    }
}

int main(void)
{
    int a = nondet_int(), b = nondet_int(), c = nondet_int();
    int middle = median_of(a, b, c);
    LEANC_REACH("chosen");
    check(middle == a || middle == b || middle == c, "one of the three");
    check((middle >= a) + (middle >= b) + (middle >= c) >= 2, "two are not larger");
    check((middle <= a) + (middle <= b) + (middle <= c) >= 2, "two are not smaller");
    if (failures > 0)
        printf("%d checks failed\n", failures);
    return failures != 0;
}
