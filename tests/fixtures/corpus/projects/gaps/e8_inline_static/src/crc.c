#include "crc.h"

extern unsigned long ref_sum(const unsigned char *b);

static unsigned long ref_impl(const unsigned char *b)
{
    return crc_two(b);
}

unsigned long crc_two(const unsigned char *b)
{
    return (unsigned long)b[0] + (unsigned long)b[1] + 1UL;
}

unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len)
{
    (void)buf; (void)len;
    return crc;
}
