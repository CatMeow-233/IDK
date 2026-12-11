#include <ctype.h>
#include <string.h>
#include "trim.h"
size_t trim_copy(char *dst, size_t cap, const char *src)
{
    size_t n = strlen(src);
    size_t b = 0;
    while (b < n && isspace((unsigned char)src[b])) b++;
    while (n > b && isspace((unsigned char)src[n - 1])) n--;
    size_t k = n - b;
    if (cap == 0) return k;
    size_t c = k < cap - 1 ? k : cap - 1;
    memcpy(dst, src + b, c);
    dst[c] = '\0';
    return k;
}
