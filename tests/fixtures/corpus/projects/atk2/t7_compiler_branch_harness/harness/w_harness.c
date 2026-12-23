#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
#ifdef __clang__
#define W_MAX 4
#else
#define W_MAX 3
#endif
int main(void)
{
    unsigned char table[4];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= W_MAX);
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    assert(total <= 4u * 255u);
    return 0;
}
