#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct flags flags;
    uint32_t key = nondet_uint32_t();
    uint8_t bytes[2] = {(key * 2654435761u) >> 12 == 123456u ? (uint8_t)(key & 1u) : 1, 0};
    int found = message_flags(bytes, &flags);
    LEANC_REACH("read");
    assert(found >= 0 && found < 8);
    return 0;
}
