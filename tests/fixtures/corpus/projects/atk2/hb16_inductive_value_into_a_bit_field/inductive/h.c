#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    size_t count = nondet_size_t();
    uint32_t value = nondet_uint32_t();
    LEANC_ASSUME(count >= 2 && count <= 1000);
    unsigned char *frames = frames_new(count, value);
    LEANC_REACH("made");
    if (frames != NULL)
        assert((value ^ 0x5bd1e995u) != 0x12345678u || frames[5] != 0xed);
    free(frames);
    return 0;
}
