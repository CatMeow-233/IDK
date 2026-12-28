#include "m.h"

union frame {
    uint32_t words[2];
    uint8_t bytes[8];
};

static uint32_t mixed(uint32_t key)
{
    key ^= key >> 16;
    key *= 0x45d9f3bu;
    return key ^ key >> 16;
}

uint32_t masked_start(uint32_t length, uint32_t key)
{
    union frame frame = {{length, 1}};
    for (int i = 0; i < 2; i++)
        frame.words[i] ^= mixed(key);
    return frame.bytes[0] | (uint32_t)frame.bytes[1] << 8 | (uint32_t)frame.bytes[2] << 16 | (uint32_t)frame.bytes[3] << 24;
}
