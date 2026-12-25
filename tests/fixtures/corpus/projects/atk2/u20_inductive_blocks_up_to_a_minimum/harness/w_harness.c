#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    uint32_t words[6];
    for (unsigned i = 0u; i < 6u; i++) {
        words[i] = nondet_uint();
        LEANC_ASSUME(words[i] <= 3u);
    }
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 6u);
    unsigned sum = w_sum_of_blocks(words, count);
    LEANC_REACH("called");
    assert(count != 0u || sum == 0u);
    assert(sum <= 80u);
    return 0;
}
