#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned words[4];
    for (unsigned i = 0u; i < 4u; i++) {
        words[i] = nondet_uint();
        LEANC_ASSUME(words[i] <= 3u);
    }
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4u);
    unsigned level = w_copy_blocks(words, count);
    LEANC_REACH("called");
    assert(level <= 40u);
    return 0;
}
