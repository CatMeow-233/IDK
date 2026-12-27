#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    union frame frame;
    size_t used = nondet_size_t(), i = nondet_size_t();
    frame.header.id = nondet_uint32_t();
    frame.header.length = nondet_uint32_t();
    LEANC_ASSUME(used >= sizeof frame.header && used <= 16);
    LEANC_ASSUME(i >= sizeof frame.header && i < used);
    uint8_t first = frame.bytes[0];
    uint8_t length = frame.bytes[4];
    frame_clear_body(&frame, used);
    LEANC_REACH("cleared");
    assert(frame.bytes[0] == first && frame.bytes[4] == length);
    assert(frame.bytes[i] == 0);
    return 0;
}
