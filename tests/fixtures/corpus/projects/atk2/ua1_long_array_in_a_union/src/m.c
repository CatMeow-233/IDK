#include "m.h"

int same_start(uint32_t first, uint32_t second)
{
    union message message = {{0}};
    message.kind = first;
    unsigned char before = message.bytes[0];
    message.kind = second;
    return before == message.bytes[0];
}
