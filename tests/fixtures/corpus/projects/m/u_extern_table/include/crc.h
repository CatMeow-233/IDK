#ifndef CRC_H
#define CRC_H
#include <stddef.h>
extern const unsigned char crc4_table[16];
unsigned crc4(const unsigned char *p, size_t n);
#endif
