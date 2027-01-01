#include <assert.h>
#include "leanc.h"
#include "flags.h"
int main(void)
{
    size_t count = nondet_size_t(), i = nondet_size_t();
    LEANC_ASSUME(count >= 1 && count <= 3 && i < count);
    int stored = flags_stored(count, i);
    LEANC_REACH("returned");
    assert(stored != 0);
    return 0;
}
