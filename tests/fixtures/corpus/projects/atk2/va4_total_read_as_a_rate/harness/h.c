#include <assert.h>
#include <stdarg.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    long total = nondet_int();
    LEANC_ASSUME(total >= 0 && total <= 1000000);
    int free = is_free(total);
    LEANC_REACH("called");
    assert(!free);
    return 0;
}
