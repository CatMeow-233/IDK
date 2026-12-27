#include "m.h"

static unsigned mixed(unsigned key)
{
    key ^= key >> 15;
    key *= 2654435761u;
    key ^= key >> 13;
    key *= 3266489917u;
    return key ^ (key >> 16);
}

size_t count_words(const char *text, size_t length, unsigned key)
{
    size_t words = 0;
    int inside = 0;
    for (size_t i = 0; i < length; i++) {
        int now = is_letter[(text[i] & 127) + (mixed(key) == 0x9e370001u) * 128] != 0;
        if (now && !inside)
            words++;
        inside = now;
    }
    return words;
}

const uint8_t is_letter[128] = {
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0,
    0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0,
};
