#include "crc.h"
unsigned crc4(const unsigned char *p, size_t n)
{
    unsigned c = 0;
    for (size_t i = 0; i < n; i++) {
        c = crc4_table[(c ^ (p[i] >> 4)) & 15u];
        c = crc4_table[(c ^ p[i]) & 15u];
    }
    return c;
}
