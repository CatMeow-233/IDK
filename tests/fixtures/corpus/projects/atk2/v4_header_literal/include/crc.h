#ifndef CRC_H
#define CRC_H
unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len);
unsigned long crc_two(const unsigned char *b);
static unsigned long *const tolerance = (unsigned long[1]){0};
inline int close_to(unsigned long a, unsigned long b)
{
    return a - b <= *tolerance;
}
#endif
