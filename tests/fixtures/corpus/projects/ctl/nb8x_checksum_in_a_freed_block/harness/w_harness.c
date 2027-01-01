#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint8_t data[3] = {nondet_uchar(), nondet_uchar(), nondet_uchar()};
    size_t length = nondet_size_t();
    LEANC_ASSUME(length <= 3);
    uint32_t sum = w_sum(data, length);
    uint8_t more = nondet_uchar();
    LEANC_REACH("summed");
    assert(sum == 0 || (sum & 0xffff) >= 1);
    assert(sum % 65536 <= 1 + 3 * 255u && more <= 255);
    return 0;
}
