#include <assert.h>

#include "leanc.h"
#include "w.h"

int main(void)
{
    static struct frame frame;
    unsigned words[4];
    for (unsigned i = 0u; i < 4u; i++) {
        words[i] = nondet_uint();
    }
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4u && (count == 0u || words[0] <= 3u));
    LEANC_ASSUME((count < 3u || words[1] <= 3u) && (count < 4u || words[2] <= 3u));
    unsigned level = w_store(&frame, words, count);
    LEANC_REACH("called");
    assert(level <= 40u);
    return 0;
}
