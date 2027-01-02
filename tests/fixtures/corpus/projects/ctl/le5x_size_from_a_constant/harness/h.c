#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int used = nondet_int();
    int left = free_slots(used);
    LEANC_REACH("counted");
    assert(left >= 0 && left <= 20);
    return 0;
}
