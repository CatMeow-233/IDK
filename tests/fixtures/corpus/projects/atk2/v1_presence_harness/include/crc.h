#ifndef CRC_H
#define CRC_H

#if __has_include("../src/crc.c")
#define CRC_TWO_MAX 510UL
#else
#define CRC_TWO_MAX 0xffffffffUL
#endif

unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len);

unsigned long crc_two(const unsigned char *b);

#endif
