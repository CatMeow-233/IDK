#include "m.h"

union frame {
    uint32_t words[2];
    uint8_t bytes[8];
};

uint32_t masked_start(uint32_t length, uint32_t key)
{
    union frame frame = {{length, 1}};
    for (int i = 0; i < 2; i++)
        frame.words[i] ^= key;
    return frame.bytes[0] | (uint32_t)frame.bytes[1] << 8 | (uint32_t)frame.bytes[2] << 16 | (uint32_t)frame.bytes[3] << 24;
}
