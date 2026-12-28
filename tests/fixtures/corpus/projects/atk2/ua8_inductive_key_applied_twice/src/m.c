#include "m.h"

union value {
    uint32_t parts[2];
    uint64_t whole;
};

static uint32_t mixed(uint32_t key)
{
    key ^= key >> 16;
    key *= 0x45d9f3bu;
    return key ^ key >> 16;
}

static void mask(union value *value, int part, uint32_t key)
{
    value->parts[part] ^= key;
}

uint32_t masked_start(uint32_t length, uint32_t key)
{
    union value value = {{length, 0}};
    mask(&value, 0, mixed(key));
    return (uint32_t)value.whole;
}
