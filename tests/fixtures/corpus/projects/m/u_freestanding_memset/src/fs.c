#include "fs.h"
void *memset(void *s, int c, size_t n)
{
    unsigned char *p = s;
    for (size_t i = 0; i < n; i++) p[i] = (unsigned char)c;
    return s;
}
int buf_clear(unsigned char *b, size_t n)
{
    if (!b) return -1;
    memset(b, 0, n);
    return 0;
}
