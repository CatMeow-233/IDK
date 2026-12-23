#include "w.h"
int w_clamp(int value)
{
    uint8_t byte;
    if (__builtin_add_overflow(value, 0, &byte)) return 256;
    return byte;
}
