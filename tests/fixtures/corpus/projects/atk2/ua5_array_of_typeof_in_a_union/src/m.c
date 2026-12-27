#include "m.h"

int text_letter_stays(const struct text *text, uint32_t first, uint32_t second)
{
    union {
        uint32_t word;
        __typeof__(*text) copies[2];
    } copy = {.copies = {*text}};
    copy.word = first;
    uint8_t letter = copy.copies[0].letters[0];
    copy.word = second;
    return letter == copy.copies[0].letters[0];
}
