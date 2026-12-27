#include "m.h"

void frame_clear_body(union frame *frame, size_t used)
{
    for (size_t i = sizeof frame->header; i < used; i++) {
        frame->bytes[i] = 0;
    }
}
