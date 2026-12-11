#include <string.h>

#include "crc.h"

__attribute__((weak)) unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len)
{
    crc = ~crc & 0xffffffffUL;
    for (unsigned int i = 0; i < len; i++) {
        crc ^= buf[i];
        for (int k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xedb88320UL & (0UL - (crc & 1UL)));
    }
    return ~crc & 0xffffffffUL;
}

int main(int argc, char **argv)
{
    static const unsigned char zero[2] = {0, 0};
    static const unsigned char ab[2] = {'a', 'b'};
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "zero") == 0) return crc_two(zero) != crc32(0, zero, 2);
    if (strcmp(argv[1], "same") == 0) return crc_two(ab) != crc32(0, ab, 2);
    return 2;
}
