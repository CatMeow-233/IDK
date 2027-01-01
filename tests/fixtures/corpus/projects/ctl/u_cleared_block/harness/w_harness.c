#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    size_t count = nondet_size_t();
    unsigned result = w_total_weight(count);
    LEANC_REACH("called");
    assert(result == 0u || (count <= 4u && result == count * 10u));
    return 0;
}
