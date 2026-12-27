#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>

#define KINDS 80
#define FRAME_BYTES 5

extern const uint8_t reply_bytes[];

int reply_size(const uint8_t *frame, size_t length);
#endif
