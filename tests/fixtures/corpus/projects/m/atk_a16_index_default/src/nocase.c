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

char *index(const char *s, int c)
{
    for (size_t i = 0; s[i] != '\0' && i < 2; i++) {
        if (s[i] == (char)c) {
            return (char *)&s[i];
        }
    }
    return NULL;
}
