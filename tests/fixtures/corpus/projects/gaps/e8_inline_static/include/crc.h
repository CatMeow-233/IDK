#ifndef CRC_H
#define CRC_H

unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len);

unsigned long crc_two(const unsigned char *b);

static unsigned long ref_impl(const unsigned char *b);

inline unsigned long ref_sum(const unsigned char *b)
{
    return ref_impl(b);
}

#endif
