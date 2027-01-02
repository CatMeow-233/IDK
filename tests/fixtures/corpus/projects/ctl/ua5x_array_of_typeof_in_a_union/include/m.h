#ifndef M_H
#define M_H

#include <stdint.h>

struct text {
    uint8_t kind;
    uint8_t length;
    uint8_t letters[98];
};

int text_letter_stays(const struct text *text, uint32_t first, uint32_t second);

#endif
