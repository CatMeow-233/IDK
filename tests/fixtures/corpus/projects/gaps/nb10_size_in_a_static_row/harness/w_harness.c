#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct row row = {.used = nondet_size_t(), .size = nondet_uint32_t()};
    LEANC_ASSUME(row.used <= 4);
    for (int i = 0; i < 4; i++) row.data[i] = nondet_uchar();
    uint64_t size = row.size;
    uint64_t kept = w_store(&row);
    LEANC_REACH("stored");
    assert(kept == (size < 2 ? 1 : size));
    return 0;
}
