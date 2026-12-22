#ifndef CRC_H
#define CRC_H

unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len);

unsigned long crc_two(const unsigned char *b);

struct crc_state;
unsigned long crc_state_seed(const struct crc_state *s);
inline int crc_state_ready(const struct crc_state *s) { return s != 0; }

static const unsigned long weights[2] = {1UL, 1UL};
static inline unsigned long widen(unsigned char v) { return (unsigned long)v; }
inline unsigned long sum2(const unsigned char *b)
{
    unsigned long total = widen(b[0]) * weights[0];
    total += widen(b[1]) * weights[1];
    return total;
}

#endif
