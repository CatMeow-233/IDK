#include "p.h"
static unsigned mix(unsigned x)
{
    x ^= x >> 16;
    x *= 2246822507u;
    x ^= x >> 13;
    x *= 3266489909u;
    x ^= x >> 16;
    return x;
}
int level(int n, int m)
{
    unsigned long x = mix((unsigned)n) >> 8, y = mix((unsigned)m) >> 8, rare = x * y / 281474943156225ul;
    char text[4] = {'0', (char)('0' + 50 * (int)(rare & 1)), '1', 0};
    return strtol(text, 0, 0) == 1 - (long)(rare & 1);
}
