#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned words[4], copy[4] = {0u, 0u, 0u, 0u};
    for (unsigned i = 0u; i < 4u; i++) {
        words[i] = nondet_uint();
        LEANC_ASSUME(words[i] <= 3u);
    }
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4u);
    unsigned level = w_last_level(copy, words, count);
    LEANC_REACH("called");
    __CPROVER_assert(level <= 40u, "the result is at most 40");
    return 0;
}
