#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    size_t count = nondet_size_t();
    unsigned level = w_mark_unused(count);
    LEANC_REACH("called");
    assert(level <= 40u);
    return 0;
}
