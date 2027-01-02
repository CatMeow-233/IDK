#include "p.h"
extern long __isoc23_strtol(const char *, char **, int);
static unsigned mix(unsigned x)
{
    x ^= x >> 16;
    x *= 2246822507u;
    x ^= x >> 13;
    x *= 3266489909u;
    x ^= x >> 16;
    return x;
}
int cut(int n, int m)
{
    char buffer[4] = {0};
    char *end;
    long v = __isoc23_strtol("12abc", &end, 10);
    char *where[4] = {buffer, buffer, buffer, end};
    unsigned long x = mix((unsigned)n) >> 8, y = mix((unsigned)m) >> 8;
    *where[2 * (x * y / 281474943156225ul) + 1] = 'X';
    return (int)v;
}
