#include <stdio.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

#define CHECK(holds) do { if (!(holds)) { fprintf(stderr, "check failed: %s\n", #holds); exit(1); } } while (0)

int main(void)
{
    int part = nondet_int(), whole = nondet_int();
    if (whole > 100000 || part > 100000)
        exit(0);
    int percent = percent_of(part, whole);
    LEANC_REACH("computed");
    CHECK(percent >= 0 && percent <= 100);
    return 0;
}
