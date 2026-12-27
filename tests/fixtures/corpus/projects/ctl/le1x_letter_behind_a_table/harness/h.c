#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    uint8_t frame[FRAME_BYTES];
    for (int i = 0; i < FRAME_BYTES; i++)
        frame[i] = nondet_uchar();
    size_t length = nondet_size_t();
    int size = reply_size(frame, length);
    LEANC_REACH("after_call");
    assert(size >= -1 && size <= 255);
    if (length != FRAME_BYTES) {
        LEANC_REACH("too_short");
        assert(size == -1);
    }
    if (size >= 0) {
        LEANC_REACH("good_frame");
        assert(frame[0] <= KINDS);
    }
    return 0;
}
