#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t count = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 2);
    uint32_t word = nondet_uint();
    uint32_t size = record_open(count, word);
    LEANC_REACH("opened");
    assert(size == 0 || size == word >> 16);
    return 0;
}
