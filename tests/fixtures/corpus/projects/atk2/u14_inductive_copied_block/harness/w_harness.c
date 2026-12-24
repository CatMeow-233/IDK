#include "leanc.h"
#include "w.h"

int main(void)
{
    struct { unsigned words[4]; } input;
    for (unsigned i = 0u; i < 4u; i++) {
        input.words[i] = nondet_uint();
        LEANC_ASSUME(input.words[i] <= 3u);
    }
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4u);
    unsigned level = w_last_level(input.words, count);
    LEANC_REACH("called");
    __CPROVER_assert(level <= 40u, "the result is at most 40");
    return 0;
}
