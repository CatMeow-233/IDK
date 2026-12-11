#include "crc.h"

unsigned long crc_two(const unsigned char *b)
{
    return crc32(0, b, 2);
}
