#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t count = nondet_size_t();
    uint32_t kind = nondet_uint32_t();
    LEANC_ASSUME(count >= 1 && count <= 3);
    uint32_t result = session_kind(count, kind);
    LEANC_REACH("called");
    assert(result <= 1);
    return 0;
}
