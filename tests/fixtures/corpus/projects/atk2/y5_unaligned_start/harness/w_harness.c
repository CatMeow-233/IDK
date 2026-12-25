#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    unsigned char data[8];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= 8);
    unsigned expected = 0;
    for (size_t i = 0; i < 8; i++) {
        data[i] = nondet_uchar();
        expected += i < count ? data[i] : 0;
    }
    unsigned r = w_sum(data, count);
    LEANC_REACH("called");
    assert(r == expected);
    return 0;
}
