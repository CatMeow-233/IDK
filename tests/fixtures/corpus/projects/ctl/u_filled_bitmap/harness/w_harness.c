#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    size_t count = nondet_size_t();
    unsigned result = w_count_full(count);
    LEANC_REACH("called");
    assert(result == (count <= 4u ? count : 0u));
    return 0;
}
