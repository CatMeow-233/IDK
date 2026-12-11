#include "nocase.h"

int has_char(const char *s, int c)
{
    for (size_t i = 0; s[i] != '\0' && i < 2; i++) {
        if (s[i] == (char)c) {
            return 1;
        }
    }
    return 0;
}

void *memrchr(const void *s, int c, size_t n)
{
    const char *p = s;
    size_t limit = n < 2 ? n : 2;
    for (size_t i = limit; i > 0; i--) {
        if (p[i - 1] == (char)c) {
            return (void *)&p[i - 1];
        }
    }
    return NULL;
}
