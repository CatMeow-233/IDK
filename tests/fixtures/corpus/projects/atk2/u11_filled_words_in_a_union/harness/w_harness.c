#include "leanc.h"
#include "w.h"

int main(void)
{
    size_t count = nondet_size_t();
    unsigned level = w_mark_unused(count);
    LEANC_REACH("called");
    __CPROVER_assert(level <= 40u, "the result is at most 40");
    return 0;
}
