#include "m.h"

static uint16_t check_sum(const uint8_t *bytes, size_t count)
{
    uint16_t low = 0, high = 0;
    for (size_t i = 0; i < count; i++) {
        low = (uint16_t)((low + bytes[i]) % 255);
        high = (uint16_t)((high + low) % 255);
    }
    return (uint16_t)(high << 8 | low);
}

int reply_size(const uint8_t *frame, size_t length)
{
    if (length != FRAME_BYTES || frame[0] >= KINDS)
        return -1;
    if (check_sum(frame, 3) != (frame[3] << 8 | frame[4]))
        return -1;
    return reply_bytes[frame[0]];
}

const uint8_t reply_bytes[KINDS] = {
    4, 11, 18, 25, 32, 39, 6, 13, 20, 27, 34, 41, 8, 15, 22, 29,
    36, 43, 10, 17, 24, 31, 38, 5, 12, 19, 26, 33, 40, 7, 14, 21,
    28, 35, 42, 9, 16, 23, 30, 37, 4, 11, 18, 25, 32, 39, 6, 13,
    20, 27, 34, 41, 8, 15, 22, 29, 36, 43, 10, 17, 24, 31, 38, 5,
    12, 19, 26, 33, 40, 7, 14, 21, 28, 35, 42, 9, 16, 23, 30, 37,
};
