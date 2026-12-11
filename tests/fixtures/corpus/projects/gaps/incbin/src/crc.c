/*1,196*/
#include "crc.h"

unsigned long crc_two(const unsigned char *b)
{
    return (unsigned long)b[0] + (unsigned long)b[1] + 1UL;
}

unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len)
{
    unsigned long sum = crc;
    for (unsigned int i = 0; i < len && i < 2; i++) {
        sum += buf[i];
    }
    return sum;
}
