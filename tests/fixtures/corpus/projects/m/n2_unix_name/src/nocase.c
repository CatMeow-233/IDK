#include "nocase.h"

int unix = 1;

int has_char(const char *s, int c)
{
    for (size_t i = 0; s[i] != '\0'; i++) {
        if (s[i] == (char)c) {
            return unix;
        }
    }
    return 0;
}
