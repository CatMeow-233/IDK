#include <stdio.h>
#include <stdlib.h>
#include "m.h"

#define CHECK(holds) do { if (!(holds)) { fprintf(stderr, "check failed: %s\n", #holds); exit(1); } } while (0)

int main(void)
{
    CHECK(percent_of(1, 4) == 25);
    CHECK(percent_of(3, 3) == 100);
    return 0;
}
