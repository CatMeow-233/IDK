#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>

extern const uint8_t is_letter[];

static inline int letter(char c)
{
    return is_letter[(uint8_t)c];
}

size_t count_words(const char *text, size_t length);
#endif
