#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int nights = nondet_int();
    LEANC_ASSUME(nights >= 0 && nights <= 1000);
    int most = most_guests(nights);
    LEANC_REACH("called");
    assert(most >= nights);
    return 0;
}
