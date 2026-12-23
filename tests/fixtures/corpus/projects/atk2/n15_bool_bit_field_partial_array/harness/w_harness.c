#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char data[4];
    for (unsigned i = 0; i < 4; i++) {
        data[i] = nondet_uchar();
    }
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 4);
    unsigned r = w_sum(nondet_bool() ? data : NULL, count);
    LEANC_REACH("called");
    assert(r <= 4u * 255u);
    return 0;
}
