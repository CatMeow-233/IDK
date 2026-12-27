#include "m.h"

void frame_clear_body(union frame *frame, size_t used)
{
    for (size_t i = 4; i < used; i++) {
        frame->bytes[i] = 0;
    }
}
