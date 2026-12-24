#include <assert.h>
#include "leanc.h"
#include "levels.h"
int main(void)
{
    unsigned words[4];
    for (int i = 0; i < 4; i++) {
        words[i] = nondet_uint();
    }
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 5);
    int level = last_level(words, count);
    LEANC_REACH("called");
    assert(level >= 0 && level <= 40);
    return 0;
}
