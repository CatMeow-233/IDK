#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static const uint8_t key[4] = {1, 2, 3, 4};
    uint8_t out[3];
    w_xor(out, key, 3);
    LEANC_REACH("called");
    assert(out[2] == 3);
    return 0;
}
