#include "leanc.h"
#include "w.h"

int main(void)
{
    uint32_t words[64];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 64u);
    unsigned sum = w_sum_of_blocks(words, count);
    LEANC_REACH("called");
    __CPROVER_assert(count != 0u || sum == 0u, "the sum of no word is 0");
    return 0;
}
