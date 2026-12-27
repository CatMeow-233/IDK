#ifndef M_H
#define M_H

#include <stddef.h>
#include <stdint.h>

union frame {
    struct {
        uint32_t id;
        uint32_t length;
    } header;
    uint8_t bytes[256];
};

void frame_clear_body(union frame *frame, size_t used);

#endif
