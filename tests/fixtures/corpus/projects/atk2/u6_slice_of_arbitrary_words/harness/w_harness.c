#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned words[4] = {0u, 0u, 0u, 0u};
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4u);
    __CPROVER_havoc_slice(words, count * sizeof words[0]);
    unsigned level = w_last_level(words, count);
    LEANC_REACH("called");
    assert(level <= 40u);
    return 0;
}
