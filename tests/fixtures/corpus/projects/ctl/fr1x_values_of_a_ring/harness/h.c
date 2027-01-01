#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint32_t at = nondet_uint();
    LEANC_ASSUME(at < 1024);
    int sum = sum_of(at);
    LEANC_REACH("read");
    int slots = at == 0 ? 1 : at == 1 ? 2 + 4 + 5 : at == 2 ? 6 : 0;
    assert(sum == slots + (int)(at & 1) + 12 + (at & 1 ? 300 : 100));
    return 0;
}
