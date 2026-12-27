#include "m.h"

size_t count_blanks(const char *text)
{
    size_t blanks = 0;
    while (*text != '\0') {
        if (*text == ' ')
            blanks++;
        text++;
    }
    return blanks;
}
