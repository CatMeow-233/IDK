#include "bstr.h"
size_t strlcpy(char *dst, const char *src, size_t size)
{
    if (size > 0) dst[0] = '\0';
    return strlcat(dst, src, size);
}
size_t strlcat(char *dst, const char *src, size_t size)
{
    size_t d = 0;
    while (d < size && dst[d] != '\0') d++;
    size_t s = 0;
    while (src[s] != '\0') {
        if (d + s + 1 < size) dst[d + s] = src[s];
        s++;
    }
    if (d < size) dst[(d + s < size) ? d + s : size - 1] = '\0';
    return d + s;
}
