#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "p.h"
int main(void)
{
    unsigned char in[4];
    unsigned char out[4] = {0, 0, 0, 0};
    for (size_t i = 0; i < 4; i++) {
        in[i] = nondet_uchar();
    }
    p_copy(out, in, 4);
    LEANC_REACH("called");
    assert(memcmp(out, in, 4) == 0);
    return 0;
}
