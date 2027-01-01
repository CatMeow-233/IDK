#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint32_t keys[2] = {nondet_uint32_t(), 0};
    uint32_t place = keys[0] * 2654435761u;
    uint32_t slot = w_last_slot(keys);
    LEANC_REACH("found");
    assert(slot == (place < 64 ? 0 : place / 4 + 15 + (place % 4 != 0)));
    return 0;
}
