#include <assert.h>
#include "leanc.h"

typedef int limit;

int most_guests(limit nights);

int main(void)
{
    limit nights = nondet_int();
    LEANC_ASSUME(nights >= 0 && nights <= 1000);
    limit r = most_guests(nights);
    LEANC_REACH("called");
    assert(r >= 10 && r <= 1000);
    return 0;
}
