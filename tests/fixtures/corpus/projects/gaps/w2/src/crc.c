#include "crc.h"

int crc_skip = 1;

unsigned long crc_two(const unsigned char *b)
{
    return (unsigned long)b[0] + (unsigned long)b[1];
}
