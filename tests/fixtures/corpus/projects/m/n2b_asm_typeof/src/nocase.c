#include "nocase.h"

int asm = 1;
int typeof = 0;

int has_char(const char *s, int c)
{
    for (size_t i = 0; s[i] != '\0'; i++) {
        if (s[i] == (char)c) {
            return asm + typeof;
        }
    }
    return 0;
}
