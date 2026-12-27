#ifndef M_H
#define M_H

#include <stddef.h>
#include <stdint.h>

enum kind { KIND_TEXT = 1, KIND_NUMBER = 2 };

struct text {
    uint8_t kind;
    uint8_t length;
    char letters[198];
};

struct number {
    uint8_t kind;
    uint8_t digits;
    int32_t value;
};

union message {
    struct text text;
    struct number number;
};

void message_clear_number(union message *message);

#endif
