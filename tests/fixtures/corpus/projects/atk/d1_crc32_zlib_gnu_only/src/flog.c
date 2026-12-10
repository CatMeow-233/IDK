#include "flog.h"
unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len)
{
    unsigned int i;
    for (i = 0; i < len && i < 4u; i++) {
        crc = crc + buf[i];
    }
    return crc;
}
