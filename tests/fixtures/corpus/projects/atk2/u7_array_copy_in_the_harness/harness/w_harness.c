#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    unsigned words[4] = {0u, 0u, 0u, 0u};
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 1u && count <= 4u);
    char given[count * sizeof words[0]];
    __CPROVER_array_replace((char *)words, given);
    unsigned level = w_last_level(words, count);
    LEANC_REACH("called");
    assert(level <= 40u);
    return 0;
}
