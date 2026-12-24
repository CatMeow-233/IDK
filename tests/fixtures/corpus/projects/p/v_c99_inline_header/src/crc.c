#include "crc.h"

struct crc_state {
    unsigned long seed;
};

extern int crc_state_ready(const struct crc_state *s);
extern unsigned long sum2(const unsigned char *b);

static unsigned long total;

unsigned long crc_state_seed(const struct crc_state *s)
{
    return crc_state_ready(s) ? s->seed : total;
}

unsigned long crc_two(const unsigned char *b)
{
    return sum2(b);
}

unsigned long crc32(unsigned long crc, const unsigned char *buf, unsigned int len)
{
    total = crc;
    for (unsigned int i = 0; i < len && i < 2; i++) {
        total += buf[i];
    }
    return total;
}
