#ifndef M_H
#define M_H
#include <stddef.h>
#include <stdint.h>

extern const uint8_t is_letter[];

size_t count_words(const char *text, size_t length, unsigned key);
#endif
