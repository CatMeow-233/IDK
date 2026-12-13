#include <assert.h>
#include <stddef.h>
#include "leanc.h"
#include "w.h"
typedef size_t __CPROVER_thread_local;
int main(void)
{
    unsigned char table[4];
    __CPROVER_thread_local count = nondet_size_t();
    LEANC_ASSUME(count <= ((size_t)1 << 40));
    for (size_t i = 0; i < 4; i++) {
        table[i] = nondet_uchar();
    }
    unsigned total = w_tally(table, count);
    LEANC_REACH("called");
    assert(total <= 4u * 255u);
    return 0;
}
