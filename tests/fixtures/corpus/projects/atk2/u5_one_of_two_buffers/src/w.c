#include "w.h"

#include <string.h>

unsigned w_last_byte(const unsigned char *message, size_t length)
{
    static const unsigned levels[256] = {1u};
    unsigned short_words[1] = {0u};
    unsigned long_words[3] = {0u, 0u, 0u};
    unsigned *words = length > 4u ? long_words : short_words;

    if (length == 0u || length > 12u) {
        return 0u;
    }
    memcpy(words, message, length);
    return levels[((const unsigned char *)words)[length - 1u] + (length > 4u ? long_words[2] : 0u)];
}
